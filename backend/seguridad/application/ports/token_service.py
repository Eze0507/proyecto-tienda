"""Contrato de aplicación para emisión y revocación de tokens JWT."""
from abc import ABC, abstractmethod
from typing import Any


class TokenServicePort(ABC):
    """Puerto para generar y revocar tokens de sesión."""

    @abstractmethod
    def generar_tokens(self, usuario: Any) -> dict[str, str]:
        """Genera un par de tokens access/refresh para el usuario dado."""

    @abstractmethod
    def revocar_refresh_token(self, refresh_token: str, usuario_id: int) -> None:
        """Valida pertenencia al usuario y revoca el refresh token indicado."""
