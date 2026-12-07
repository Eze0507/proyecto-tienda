"""Adaptador SimpleJWT para emisión y revocación de tokens."""
from typing import Any

from rest_framework_simplejwt.tokens import RefreshToken

from seguridad.application.ports.token_service import TokenServicePort


class SimpleJWTTokenService(TokenServicePort):
    """Gestiona la generación y revocación de tokens JWT con SimpleJWT."""

    def generar_tokens(self, usuario: Any) -> dict[str, str]:
        refresh = RefreshToken.for_user(usuario)
        return {
            "access": str(refresh.access_token),
            "refresh": str(refresh),
        }

    def revocar_token(self, refresh_token: str) -> None:
        token = RefreshToken(refresh_token)
        token.blacklist()
