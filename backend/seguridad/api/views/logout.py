"""Adaptador HTTP para el cierre de sesión de administradores."""
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.infrastructure.transaction import DjangoTransactionManager
from seguridad.api.mixins import AuditoriaPermisoMixin
from seguridad.api.serializers.logout import LogoutSerializer
from seguridad.api.utils.auditoria import obtener_contexto
from seguridad.application.use_cases.logout import LogoutUseCase
from seguridad.domain.enums import AccionEvento, EntidadEvento, TipoEvento
from seguridad.domain.exceptions import (
    RolNoAutorizadoError,
    TokenInvalidoError,
    TokenYaRevocadoError,
)
from seguridad.infrastructure.repositories.auth import DjangoAuthRepository
from seguridad.infrastructure.services.token_service import SimpleJWTTokenService


class LogoutView(AuditoriaPermisoMixin, APIView):
    """Endpoint autenticado para revocar el refresh token del administrador."""

    permission_classes = [IsAuthenticated]

    auditoria_tipo_evento = TipoEvento.USUARIOS
    auditoria_entidad = EntidadEvento.USUARIOS
    auditoria_acciones = {"POST": AccionEvento.CERRAR_SESION}

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        es_administrador = DjangoAuthRepository().es_administrador(request.user)
        caso_uso = LogoutUseCase(
            token_service=SimpleJWTTokenService(),
            auditoria=self.obtener_auditoria(),
            transaccion=DjangoTransactionManager(),
        )

        try:
            caso_uso.ejecutar(
                refresh_token=serializer.validated_data["refresh"],
                usuario_id=request.user.id,
                es_administrador=es_administrador,
                contexto=obtener_contexto(request),
            )
        except RolNoAutorizadoError as exc:
            raise PermissionDenied(str(exc)) from exc
        except (TokenInvalidoError, TokenYaRevocadoError) as exc:
            raise ValidationError({"refresh": str(exc)}) from exc

        return Response(
            {"detail": "Sesión cerrada correctamente."},
            status=status.HTTP_200_OK,
        )
