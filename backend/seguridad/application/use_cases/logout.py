"""Caso de uso de cierre de sesión para administradores."""
from dataclasses import replace

from core.application.ports.transaction import TransactionManagerPort
from seguridad.application.ports.token_service import TokenServicePort
from seguridad.application.services.auditoria import AuditoriaService, ContextoAuditoria
from seguridad.domain.enums import AccionEvento, EntidadEvento, MotivoEvento, TipoEvento
from seguridad.domain.exceptions import (
    RolNoAutorizadoError,
    TokenInvalidoError,
    TokenYaRevocadoError,
)


class LogoutUseCase:
    """Coordina la revocación del refresh token y su registro en bitácora."""

    def __init__(
        self,
        token_service: TokenServicePort,
        auditoria: AuditoriaService,
        transaccion: TransactionManagerPort,
    ):
        self.token_service = token_service
        self.auditoria = auditoria
        self.transaccion = transaccion

    def _preparar_contexto(
        self, contexto_base: ContextoAuditoria | None
    ) -> ContextoAuditoria:
        # En el cierre de sesión web de administrador no hay sucursal asociada.
        ctx = contexto_base or ContextoAuditoria()
        return replace(ctx, sucursal_id=None, sucursal_nombre=None)

    def _auditar_fallo(
        self,
        *,
        motivo: MotivoEvento,
        registro_id: str,
        contexto: ContextoAuditoria,
    ) -> None:
        self.auditoria.registrar_fallo(
            tipo_evento=TipoEvento.USUARIOS,
            accion=AccionEvento.CERRAR_SESION,
            entidad=EntidadEvento.USUARIOS,
            motivo=motivo,
            registro_id=registro_id,
            contexto=contexto,
        )

    def ejecutar(
        self,
        refresh_token: str,
        usuario_id: int,
        *,
        es_administrador: bool = True,
        contexto: ContextoAuditoria | None = None,
    ) -> None:
        ctx = self._preparar_contexto(contexto)
        registro_id = str(usuario_id)

        if not es_administrador:
            self._auditar_fallo(
                motivo=MotivoEvento.ROL_NO_AUTORIZADO,
                registro_id=registro_id,
                contexto=ctx,
            )
            raise RolNoAutorizadoError(
                "El usuario no tiene permisos de administrador para cerrar sesión web."
            )

        try:
            with self.transaccion.atomic():
                self.token_service.revocar_refresh_token(refresh_token, usuario_id)
                self.auditoria.registrar_exito(
                    tipo_evento=TipoEvento.USUARIOS,
                    accion=AccionEvento.CERRAR_SESION,
                    entidad=EntidadEvento.USUARIOS,
                    registro_id=registro_id,
                    contexto=ctx,
                )
        except TokenInvalidoError:
            self._auditar_fallo(
                motivo=MotivoEvento.TOKEN_INVALIDO,
                registro_id=registro_id,
                contexto=ctx,
            )
            raise
        except TokenYaRevocadoError:
            self._auditar_fallo(
                motivo=MotivoEvento.TOKEN_YA_REVOCADO,
                registro_id=registro_id,
                contexto=ctx,
            )
            raise
