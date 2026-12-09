"""Pruebas unitarias para el caso de uso IniciarSesion con puertos simulados."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from unittest import TestCase

from core.application.ports.transaction import TransactionManagerPort
from seguridad.application.ports.auth import AuthenticationRepositoryPort
from seguridad.application.ports.bitacora import (
    BitacoraRepositoryPort,
    RegistroAuditoriaDTO,
)
from seguridad.application.ports.token_service import TokenServicePort
from seguridad.application.services.auditoria import AuditoriaService, ContextoAuditoria
from seguridad.application.use_cases.login import IniciarSesion
from seguridad.domain.enums import (
    AccionEvento,
    EntidadEvento,
    MotivoEvento,
    OrigenEvento,
    ResultadoEvento,
    TipoEvento,
)
from seguridad.domain.exceptions import (
    CredencialesInvalidasError,
    RolNoAutorizadoError,
    UsuarioBloqueadoError,
    UsuarioInactivoError,
)


@dataclass
class FakeUsuario:
    id: int
    username: str
    password: str
    is_active: bool = True
    es_admin: bool = True
    intentos_fallidos: int = 0
    inicio_ventana: datetime | None = None
    bloqueo_hasta: datetime | None = None
    last_login: datetime | None = None

    def __str__(self) -> str:
        return self.username


class FakeAuthRepository(AuthenticationRepositoryPort):
    def __init__(self, usuarios: list[FakeUsuario]):
        self.usuarios = {u.username: u for u in usuarios}

    def obtener_por_username(self, username: str) -> FakeUsuario | None:
        return self.usuarios.get(username)

    def verificar_password(self, usuario: FakeUsuario, password: str) -> bool:
        return usuario.password == password

    def es_administrador(self, usuario: FakeUsuario) -> bool:
        return usuario.es_admin

    def actualizar_estado_bloqueo(
        self,
        usuario: FakeUsuario,
        *,
        intentos_fallidos: int,
        inicio_ventana: datetime | None,
        bloqueo_hasta: datetime | None,
    ) -> None:
        usuario.intentos_fallidos = intentos_fallidos
        usuario.inicio_ventana = inicio_ventana
        usuario.bloqueo_hasta = bloqueo_hasta

    def registrar_acceso_exitoso(
        self, usuario: FakeUsuario, *, fecha_acceso: datetime
    ) -> None:
        usuario.intentos_fallidos = 0
        usuario.inicio_ventana = None
        usuario.bloqueo_hasta = None
        usuario.last_login = fecha_acceso


class FakeTokenService(TokenServicePort):
    def generar_tokens(self, usuario: FakeUsuario) -> dict[str, str]:
        return {
            "access": f"access-{usuario.username}",
            "refresh": f"refresh-{usuario.username}",
        }

    def revocar_refresh_token(self, refresh_token: str, usuario_id: int) -> None:
        pass


class FakeBitacoraRepository(BitacoraRepositoryPort):
    def __init__(self, fallar: bool = False):
        self.registros: list[RegistroAuditoriaDTO] = []
        self.fallar = fallar

    def guardar(self, registro: RegistroAuditoriaDTO) -> None:
        if self.fallar:
            raise RuntimeError("Error simulado en bitacora")
        self.registros.append(registro)


class FakeTransactionManager(TransactionManagerPort):
    def __init__(self):
        self.en_transaccion = False
        self.commits = 0
        self.rollbacks = 0

    @contextmanager
    def atomic(self):
        self.en_transaccion = True
        try:
            yield
            self.commits += 1
        except Exception:
            self.rollbacks += 1
            raise
        finally:
            self.en_transaccion = False


class IniciarSesionUnitTests(TestCase):
    def setUp(self):
        self.ahora = datetime(2026, 12, 7, 18, 0, tzinfo=timezone.utc)
        self.contexto = ContextoAuditoria(ip="192.168.1.50", origen=OrigenEvento.WEB)
        self.admin = FakeUsuario(
            id=1,
            username="admin",
            password="secret",
            intentos_fallidos=3,
            inicio_ventana=self.ahora - timedelta(minutes=5),
        )
        self.inactivo = FakeUsuario(
            id=2, username="inactivo", password="secret", is_active=False
        )
        self.cajero = FakeUsuario(
            id=3, username="cajero", password="secret", es_admin=False
        )
        self.auth_repo = FakeAuthRepository([self.admin, self.inactivo, self.cajero])
        self.token_service = FakeTokenService()
        self.bitacora_repo = FakeBitacoraRepository()
        self.transaccion = FakeTransactionManager()

    def _crear_caso_uso(self, *, bitacora_repo=None, reloj=None) -> IniciarSesion:
        return IniciarSesion(
            auth_repository=self.auth_repo,
            token_service=self.token_service,
            auditoria=AuditoriaService(bitacora_repo or self.bitacora_repo),
            transaccion=self.transaccion,
            max_intentos=5,
            ventana_minutos=15,
            bloqueo_minutos=15,
            clock=reloj or (lambda: self.ahora),
        )

    def test_login_exitoso_limpia_bloqueo_y_audita_en_transaccion(self):
        caso_uso = self._crear_caso_uso()
        resultado = caso_uso.ejecutar("admin", "secret", self.contexto)

        self.assertEqual(resultado.access, "access-admin")
        self.assertEqual(resultado.refresh, "refresh-admin")
        self.assertEqual(self.admin.intentos_fallidos, 0)
        self.assertIsNone(self.admin.inicio_ventana)
        self.assertIsNone(self.admin.bloqueo_hasta)
        self.assertEqual(self.admin.last_login, self.ahora)
        self.assertEqual(self.transaccion.commits, 1)
        self.assertEqual(self.transaccion.rollbacks, 0)

        self.assertEqual(len(self.bitacora_repo.registros), 1)
        reg = self.bitacora_repo.registros[0]
        self.assertEqual(reg.tipo_evento, TipoEvento.USUARIOS.value)
        self.assertEqual(reg.accion, AccionEvento.INICIAR_SESION.value)
        self.assertEqual(reg.resultado, ResultadoEvento.EXITOSO.value)
        self.assertEqual(reg.entidad, EntidadEvento.USUARIOS.value)
        self.assertEqual(reg.usuario_id, 1)
        self.assertEqual(reg.usuario_nombre, "admin")
        self.assertIsNone(reg.sucursal_id)
        self.assertEqual(reg.ip, "192.168.1.50")
        self.assertEqual(reg.origen, OrigenEvento.WEB.value)
        self.assertIsNone(reg.datos_anteriores)
        self.assertIsNone(reg.datos_nuevos)

    def test_error_en_auditoria_de_exito_revierte_transaccion(self):
        caso_uso = self._crear_caso_uso(
            bitacora_repo=FakeBitacoraRepository(fallar=True)
        )
        with self.assertRaises(RuntimeError):
            caso_uso.ejecutar("admin", "secret", self.contexto)
        self.assertEqual(self.transaccion.rollbacks, 1)
        self.assertEqual(self.transaccion.commits, 0)

    def test_usuario_inexistente_falla_sin_transaccion_y_audita_username(self):
        caso_uso = self._crear_caso_uso()
        with self.assertRaises(CredencialesInvalidasError):
            caso_uso.ejecutar("fantasma", "secret", self.contexto)

        self.assertEqual(self.transaccion.commits, 0)
        self.assertEqual(self.transaccion.rollbacks, 0)
        reg = self.bitacora_repo.registros[0]
        self.assertEqual(reg.resultado, ResultadoEvento.FALLIDO.value)
        self.assertEqual(reg.motivo, MotivoEvento.CREDENCIALES_INVALIDAS.value)
        self.assertIsNone(reg.usuario_id)
        self.assertEqual(reg.usuario_nombre, "fantasma")

    def test_usuario_inactivo_es_rechazado_y_auditado(self):
        caso_uso = self._crear_caso_uso()
        with self.assertRaises(UsuarioInactivoError):
            caso_uso.ejecutar("inactivo", "secret", self.contexto)

        reg = self.bitacora_repo.registros[0]
        self.assertEqual(reg.motivo, MotivoEvento.USUARIO_INACTIVO.value)
        self.assertEqual(reg.usuario_id, 2)

    def test_usuario_sin_rol_admin_es_rechazado_y_auditado(self):
        caso_uso = self._crear_caso_uso()
        with self.assertRaises(RolNoAutorizadoError):
            caso_uso.ejecutar("cajero", "secret", self.contexto)

        reg = self.bitacora_repo.registros[0]
        self.assertEqual(reg.motivo, MotivoEvento.ROL_NO_AUTORIZADO.value)
        self.assertEqual(reg.usuario_id, 3)

    def test_bloqueo_vigente_rechaza_incluso_con_password_valida(self):
        self.admin.bloqueo_hasta = self.ahora + timedelta(minutes=10)
        caso_uso = self._crear_caso_uso()
        with self.assertRaises(UsuarioBloqueadoError):
            caso_uso.ejecutar("admin", "secret", self.contexto)

        reg = self.bitacora_repo.registros[0]
        self.assertEqual(reg.motivo, MotivoEvento.USUARIO_BLOQUEADO.value)

    def test_cinco_intentos_fallidos_en_ventana_bloquean_por_15_minutos(self):
        self.admin.intentos_fallidos = 0
        self.admin.inicio_ventana = None
        tiempo = self.ahora
        caso_uso = self._crear_caso_uso(reloj=lambda: tiempo)

        for esperado in range(1, 5):
            with self.assertRaises(CredencialesInvalidasError):
                caso_uso.ejecutar("admin", "mal", self.contexto)
            self.assertEqual(self.admin.intentos_fallidos, esperado)
            self.assertIsNone(self.admin.bloqueo_hasta)
            tiempo += timedelta(minutes=2)

        with self.assertRaises(UsuarioBloqueadoError):
            caso_uso.ejecutar("admin", "mal", self.contexto)

        self.assertEqual(self.admin.intentos_fallidos, 5)
        self.assertEqual(self.admin.bloqueo_hasta, tiempo + timedelta(minutes=15))
        self.assertEqual(
            self.bitacora_repo.registros[-1].motivo,
            MotivoEvento.USUARIO_BLOQUEADO.value,
        )

    def test_ventana_expirada_reinicia_conteo_en_uno(self):
        self.admin.intentos_fallidos = 4
        self.admin.inicio_ventana = self.ahora - timedelta(minutes=15)
        caso_uso = self._crear_caso_uso()

        with self.assertRaises(CredencialesInvalidasError):
            caso_uso.ejecutar("admin", "mal", self.contexto)

        self.assertEqual(self.admin.intentos_fallidos, 1)
        self.assertEqual(self.admin.inicio_ventana, self.ahora)
        self.assertIsNone(self.admin.bloqueo_hasta)

    def test_desbloqueo_automatico_al_expirar_los_15_minutos(self):
        self.admin.intentos_fallidos = 5
        self.admin.inicio_ventana = self.ahora - timedelta(minutes=20)
        self.admin.bloqueo_hasta = self.ahora - timedelta(seconds=1)
        caso_uso = self._crear_caso_uso()

        resultado = caso_uso.ejecutar("admin", "secret", self.contexto)
        self.assertEqual(resultado.access, "access-admin")
        self.assertEqual(self.admin.intentos_fallidos, 0)
        self.assertIsNone(self.admin.bloqueo_hasta)

    def test_fallo_en_bitacora_no_oculta_rechazo_de_login(self):
        caso_uso = self._crear_caso_uso(
            bitacora_repo=FakeBitacoraRepository(fallar=True)
        )
        with self.assertLogs("seguridad.application.services.auditoria", level="ERROR"):
            with self.assertRaises(CredencialesInvalidasError):
                caso_uso.ejecutar("admin", "mal", self.contexto)
