"""Adaptador HTTP para el inicio de sesión de administradores."""
from django.conf import settings
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core.infrastructure.transaction import DjangoTransactionManager
from seguridad.api.mixins import AuditoriaPermisoMixin
from seguridad.api.serializers.login import LoginEntradaSerializer, LoginSalidaSerializer
from seguridad.api.utils.auditoria import obtener_contexto
from seguridad.application.use_cases.login import IniciarSesion
from seguridad.domain.enums import AccionEvento, EntidadEvento, TipoEvento
from seguridad.domain.exceptions import (
    CredencialesInvalidasError,
    RolNoAutorizadoError,
    UsuarioBloqueadoError,
    UsuarioInactivoError,
    PermisoInsuficienteError,
)
from seguridad.infrastructure.repositories.auth import DjangoAuthRepository
from seguridad.infrastructure.services.token_service import SimpleJWTTokenService


class LoginView(AuditoriaPermisoMixin, APIView):
    """Endpoint público de autenticación JWT para administradores web."""

    authentication_classes = []
    permission_classes = [AllowAny]

    auditoria_tipo_evento = TipoEvento.USUARIOS
    auditoria_entidad = EntidadEvento.USUARIOS
    auditoria_acciones = {"POST": AccionEvento.INICIAR_SESION}

    def get_authenticate_header(self, request):
        return "Bearer"

    def post(self, request):
        serializer = LoginEntradaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        datos = serializer.validated_data
        caso_uso = IniciarSesion(
            auth_repository=DjangoAuthRepository(),
            token_service=SimpleJWTTokenService(),
            auditoria=self.obtener_auditoria(),
            transaccion=DjangoTransactionManager(),
            max_intentos=settings.AUTH_MAX_INTENTOS_FALLIDOS,
            ventana_minutos=settings.AUTH_VENTANA_MINUTOS,
            bloqueo_minutos=settings.AUTH_BLOQUEO_MINUTOS,
            clock=timezone.now,
        )

        try:
            resultado = caso_uso.ejecutar(
                username=datos["username"],
                password=datos["password"],
                contexto=obtener_contexto(request),
            )
        except CredencialesInvalidasError as exc:
            raise AuthenticationFailed(str(exc)) from exc
        except (
            UsuarioInactivoError,
            UsuarioBloqueadoError,
            RolNoAutorizadoError,
            PermisoInsuficienteError,
        ) as exc:
            raise PermissionDenied(str(exc)) from exc

        salida = LoginSalidaSerializer(resultado)
        return Response(salida.data, status=status.HTTP_200_OK)
