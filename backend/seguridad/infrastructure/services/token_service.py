"""Adaptador SimpleJWT para emisión y revocación de tokens."""
from typing import Any

from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from seguridad.application.ports.token_service import TokenServicePort
from seguridad.domain.exceptions import TokenInvalidoError, TokenYaRevocadoError


class SimpleJWTTokenService(TokenServicePort):
    """Gestiona la generación y revocación de tokens JWT con SimpleJWT."""

    def generar_tokens(self, usuario: Any) -> dict[str, str]:
        refresh = RefreshToken.for_user(usuario)
        return {
            "access": str(refresh.access_token),
            "refresh": str(refresh),
        }

    def revocar_refresh_token(self, refresh_token: str, usuario_id: int) -> None:
        try:
            token = RefreshToken(refresh_token)
        except TokenError as exc:
            if "blacklisted" in str(exc).lower():
                raise TokenYaRevocadoError(
                    "El token de refresco ya fue revocado."
                ) from exc
            raise TokenInvalidoError(
                "El token de refresco es inválido o ha expirado."
            ) from exc

        token_user_id = token.get("user_id")
        if token_user_id is None or str(token_user_id) != str(usuario_id):
            raise TokenInvalidoError(
                "El token de refresco no pertenece al usuario autenticado."
            )

        _, creado = token.blacklist()
        if not creado:
            raise TokenYaRevocadoError("El token de refresco ya fue revocado.")
