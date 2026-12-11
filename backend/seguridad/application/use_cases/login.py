"""Caso de uso de inicio de sesión para administradores."""
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any

from core.application.ports.transaction import TransactionManagerPort
from seguridad.application.ports.auth import AuthenticationRepositoryPort
from seguridad.application.ports.token_service import TokenServicePort
from seguridad.application.services.auditoria import AuditoriaService, ContextoAuditoria
from seguridad.domain.enums import AccionEvento, EntidadEvento, MotivoEvento, TipoEvento
from seguridad.domain.exceptions import (
    CredencialesInvalidasError,
    RolNoAutorizadoError,
    UsuarioBloqueadoError,
    UsuarioInactivoError,
    PermisoInsuficienteError
)

PERMISO_WEB_ADMIN = "seguridad.acceder_web_administrativa"

@dataclass(frozen=True)
class ResultadoInicioSesion:
    """Resultado devuelto al autenticar exitosamente a un administrador."""

    access: str
    refresh: str
    usuario: Any


class IniciarSesion:
    """Coordina la autenticación web de administradores con bloqueo y bitácora."""

    def __init__(
        self,
        auth_repository: AuthenticationRepositoryPort,
        token_service: TokenServicePort,
        auditoria: AuditoriaService,
        transaccion: TransactionManagerPort,
        *,
        max_intentos: int = 5,
        ventana_minutos: int = 15,
        bloqueo_minutos: int = 15,
        clock: Callable[[], datetime] | None = None,
    ):
        self.auth_repository = auth_repository
        self.token_service = token_service
        self.auditoria = auditoria
        self.transaccion = transaccion
        self.max_intentos = max_intentos
        self.ventana_minutos = ventana_minutos
        self.bloqueo_minutos = bloqueo_minutos
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _enriquecer_contexto(
        self,
        contexto_base: ContextoAuditoria,
        *,
        usuario_id: int | None,
        usuario_nombre: str,
    ) -> ContextoAuditoria:
        # En el login web de administrador no hay sucursal activa asociada.
        return replace(
            contexto_base,
            usuario_id=usuario_id,
            usuario_nombre=usuario_nombre,
            sucursal_id=None,
            sucursal_nombre=None,
        )

    def _auditar_fallo(
        self,
        *,
        motivo: MotivoEvento,
        contexto: ContextoAuditoria,
        registro_id: str | None = None,
    ) -> None:
        self.auditoria.registrar_fallo(
            tipo_evento=TipoEvento.USUARIOS,
            accion=AccionEvento.INICIAR_SESION,
            entidad=EntidadEvento.USUARIOS,
            motivo=motivo,
            registro_id=registro_id,
            contexto=contexto,
        )
    
    @staticmethod
    def _extraer_permisos(usuario) -> set[str]:
        permisos = set()
        for grupo in usuario.groups.all():
            for p in grupo.permissions.all():
                permisos.add(f"{p.content_type.app_label}.{p.codename}")
        for p in usuario.user_permissions.all():
            permisos.add(f"{p.content_type.app_label}.{p.codename}")
        return permisos

    def _registrar_intento_fallido(
        self,
        usuario: Any,
        *,
        ahora: datetime,
        contexto: ContextoAuditoria,
        registro_id: str,
    ) -> None:
        ventana = timedelta(minutes=self.ventana_minutos)
        ventana_expirada = (
            usuario.inicio_ventana is None
            or (ahora - usuario.inicio_ventana) >= ventana
        )

        if ventana_expirada:
            intentos = 1
            inicio_ventana = ahora
        else:
            intentos = usuario.intentos_fallidos + 1
            inicio_ventana = usuario.inicio_ventana

        bloqueado_ahora = intentos >= self.max_intentos
        bloqueo_hasta = (
            ahora + timedelta(minutes=self.bloqueo_minutos)
            if bloqueado_ahora
            else None
        )

        # Fuera de atomic() para no perder el conteo ni la bitácora al lanzar excepción.
        self.auth_repository.actualizar_estado_bloqueo(
            usuario,
            intentos_fallidos=intentos,
            inicio_ventana=inicio_ventana,
            bloqueo_hasta=bloqueo_hasta,
        )

        if bloqueado_ahora:
            self._auditar_fallo(
                motivo=MotivoEvento.USUARIO_BLOQUEADO,
                contexto=contexto,
                registro_id=registro_id,
            )
            raise UsuarioBloqueadoError(
                "La cuenta ha sido bloqueada temporalmente por múltiples intentos fallidos."
            )

        self._auditar_fallo(
            motivo=MotivoEvento.CREDENCIALES_INVALIDAS,
            contexto=contexto,
            registro_id=registro_id,
        )
        raise CredencialesInvalidasError("Credenciales inválidas.")

    def ejecutar(
        self,
        username: str,
        password: str,
        contexto: ContextoAuditoria | None = None,
    ) -> ResultadoInicioSesion:
        ctx_base = contexto or ContextoAuditoria()
        usuario = self.auth_repository.obtener_por_username(username)

        if usuario is None:
            self._auditar_fallo(
                motivo=MotivoEvento.CREDENCIALES_INVALIDAS,
                contexto=self._enriquecer_contexto(
                    ctx_base, usuario_id=None, usuario_nombre=username
                ),
            )
            raise CredencialesInvalidasError("Credenciales inválidas.")
        
        registro_id = str(usuario.id)
        ctx_usuario = self._enriquecer_contexto(
            ctx_base, usuario_id=usuario.id, usuario_nombre=str(usuario)
        )

        if not usuario.is_active:
            self._auditar_fallo(
                motivo=MotivoEvento.USUARIO_INACTIVO,
                contexto=ctx_usuario,
                registro_id=registro_id,
            )
            raise UsuarioInactivoError("El usuario se encuentra inactivo.")
        
        ahora = self.clock()
        if usuario.bloqueo_hasta is not None and usuario.bloqueo_hasta > ahora:
            self._auditar_fallo(
                motivo=MotivoEvento.USUARIO_BLOQUEADO,
                contexto=ctx_usuario,
                registro_id=registro_id,
            )
            raise UsuarioBloqueadoError(
                "La cuenta se encuentra bloqueada temporalmente. Intente más tarde."
            )
        
        if not self.auth_repository.verificar_password(usuario, password):
            self._registrar_intento_fallido(
                usuario,
                ahora=ahora,
                contexto=ctx_usuario,
                registro_id=registro_id,
            )
            raise
        
        permiso = self._extraer_permisos(usuario)
        
        if PERMISO_WEB_ADMIN not in permiso and not usuario.is_superuser: 
            self._auditar_fallo(
                motivo=MotivoEvento.PERMISO_INSUFICIENTE,
                contexto=ctx_usuario,
                registro_id=registro_id,
            )
            raise PermisoInsuficienteError(
                "No tienes el permiso para acceder a la web administrativa"
            )

        with self.transaccion.atomic():
            self.auth_repository.registrar_acceso_exitoso(usuario, fecha_acceso=ahora)
            self.auditoria.registrar_exito(
                tipo_evento=TipoEvento.USUARIOS,
                accion=AccionEvento.INICIAR_SESION,
                entidad=EntidadEvento.USUARIOS,
                registro_id=registro_id,
                contexto=ctx_usuario,
            )
            tokens = self.token_service.generar_tokens(usuario)

        return ResultadoInicioSesion(
            access=tokens["access"],
            refresh=tokens["refresh"],
            usuario=usuario,
        )
