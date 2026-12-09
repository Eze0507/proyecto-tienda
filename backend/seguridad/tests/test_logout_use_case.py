"""Pruebas unitarias para LogoutUseCase con puertos simulados."""
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest import TestCase

from core.application.ports.transaction import TransactionManagerPort
from seguridad.application.ports.bitacora import (
    BitacoraRepositoryPort,
    RegistroAuditoriaDTO,
)
from seguridad.application.ports.token_service import TokenServicePort
from seguridad.application.services.auditoria import AuditoriaService, ContextoAuditoria
from seguridad.application.use_cases.logout import LogoutUseCase
from seguridad.domain.enums import (
    AccionEvento,
    EntidadEvento,
    MotivoEvento,
    OrigenEvento,
    ResultadoEvento,
    TipoEvento,
)
from seguridad.domain.exceptions import (
    RolNoAutorizadoError,
    TokenInvalidoError,
    TokenYaRevocadoError,
)


class FakeTokenService(TokenServicePort):
    def __init__(self, error: Exception | None = None):
        self.error = error
        self.revocados: list[tuple[str, int]] = []

    def generar_tokens(self, usuario) -> dict[str, str]:
        return {"access": "acc", "refresh": "ref"}

    def revocar_refresh_token(self, refresh_token: str, usuario_id: int) -> None:
        if self.error is not None:
            raise self.error
        self.revocados.append((refresh_token, usuario_id))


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
        self.commits = 0
        self.rollbacks = 0
        self.activa = False

    @contextmanager
    def atomic(self):
        self.activa = True
        try:
            yield
            self.commits += 1
        except Exception:
            self.rollbacks += 1
            raise
        finally:
            self.activa = False


class LogoutUseCaseUnitTests(TestCase):
    def setUp(self):
        self.contexto = ContextoAuditoria(
            usuario_id=1,
            usuario_nombre="admin",
            sucursal_id=99,
            sucursal_nombre="Sucursal Ignorada",
            ip="10.0.0.5",
            origen=OrigenEvento.WEB,
        )
        self.bitacora_repo = FakeBitacoraRepository()
        self.transaccion = FakeTransactionManager()

    def _crear_caso_uso(
        self, *, token_service=None, bitacora_repo=None
    ) -> LogoutUseCase:
        return LogoutUseCase(
            token_service=token_service or FakeTokenService(),
            auditoria=AuditoriaService(bitacora_repo or self.bitacora_repo),
            transaccion=self.transaccion,
        )

    def test_logout_exitoso_revoca_y_audita_en_transaccion(self):
        token_service = FakeTokenService()
        caso_uso = self._crear_caso_uso(token_service=token_service)

        caso_uso.ejecutar(
            "refresh-secreto", 1, es_administrador=True, contexto=self.contexto
        )

        self.assertEqual(token_service.revocados, [("refresh-secreto", 1)])
        self.assertEqual(self.transaccion.commits, 1)
        self.assertEqual(self.transaccion.rollbacks, 0)

        reg = self.bitacora_repo.registros[0]
        self.assertEqual(reg.tipo_evento, TipoEvento.USUARIOS.value)
        self.assertEqual(reg.accion, AccionEvento.CERRAR_SESION.value)
        self.assertEqual(reg.resultado, ResultadoEvento.EXITOSO.value)
        self.assertEqual(reg.entidad, EntidadEvento.USUARIOS.value)
        self.assertEqual(reg.usuario_id, 1)
        self.assertIsNone(reg.sucursal_id)
        self.assertIsNone(reg.sucursal_nombre)
        self.assertEqual(reg.ip, "10.0.0.5")
        self.assertIsNone(reg.datos_anteriores)
        self.assertIsNone(reg.datos_nuevos)

    def test_error_en_auditoria_de_exito_revierte_transaccion(self):
        caso_uso = self._crear_caso_uso(
            bitacora_repo=FakeBitacoraRepository(fallar=True)
        )
        with self.assertRaises(RuntimeError):
            caso_uso.ejecutar("refresh-secreto", 1, contexto=self.contexto)
        self.assertEqual(self.transaccion.rollbacks, 1)
        self.assertEqual(self.transaccion.commits, 0)

    def test_token_invalido_se_audita_fuera_de_transaccion(self):
        caso_uso = self._crear_caso_uso(
            token_service=FakeTokenService(error=TokenInvalidoError("invalido"))
        )
        with self.assertRaises(TokenInvalidoError):
            caso_uso.ejecutar("bad-token", 1, contexto=self.contexto)

        self.assertEqual(self.transaccion.rollbacks, 1)
        self.assertFalse(self.transaccion.activa)
        reg = self.bitacora_repo.registros[0]
        self.assertEqual(reg.resultado, ResultadoEvento.FALLIDO.value)
        self.assertEqual(reg.motivo, MotivoEvento.TOKEN_INVALIDO.value)
        self.assertNotIn("bad-token", str(reg))

    def test_token_ya_revocado_se_audita_fuera_de_transaccion(self):
        caso_uso = self._crear_caso_uso(
            token_service=FakeTokenService(error=TokenYaRevocadoError("revocado"))
        )
        with self.assertRaises(TokenYaRevocadoError):
            caso_uso.ejecutar("revoked-token", 1, contexto=self.contexto)

        self.assertEqual(self.transaccion.rollbacks, 1)
        reg = self.bitacora_repo.registros[0]
        self.assertEqual(reg.motivo, MotivoEvento.TOKEN_YA_REVOCADO.value)

    def test_rol_no_autorizado_no_revoca_y_audita_fallo(self):
        token_service = FakeTokenService()
        caso_uso = self._crear_caso_uso(token_service=token_service)

        with self.assertRaises(RolNoAutorizadoError):
            caso_uso.ejecutar(
                "refresh-secreto", 3, es_administrador=False, contexto=self.contexto
            )

        self.assertEqual(token_service.revocados, [])
        self.assertEqual(self.transaccion.commits, 0)
        self.assertEqual(self.transaccion.rollbacks, 0)
        reg = self.bitacora_repo.registros[0]
        self.assertEqual(reg.motivo, MotivoEvento.ROL_NO_AUTORIZADO.value)

    def test_fallo_en_bitacora_no_oculta_error_de_token(self):
        caso_uso = self._crear_caso_uso(
            token_service=FakeTokenService(error=TokenInvalidoError("invalido")),
            bitacora_repo=FakeBitacoraRepository(fallar=True),
        )
        with self.assertLogs("seguridad.application.services.auditoria", level="ERROR"):
            with self.assertRaises(TokenInvalidoError):
                caso_uso.ejecutar("bad-token", 1, contexto=self.contexto)
