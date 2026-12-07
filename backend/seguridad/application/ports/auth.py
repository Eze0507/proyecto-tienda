"""Contratos de persistencia para autenticación."""
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any


class AuthenticationRepositoryPort(ABC):
    """Puerto de acceso a credenciales y estado de bloqueo del usuario."""

    @abstractmethod
    def obtener_por_username(self, username: str) -> Any | None:
        """Obtiene el usuario con sus roles y permisos por nombre de usuario."""

    @abstractmethod
    def verificar_password(self, usuario: Any, password: str) -> bool:
        """Verifica si la contraseña en texto plano coincide con el hash almacenado."""

    @abstractmethod
    def es_administrador(self, usuario: Any) -> bool:
        """Indica si el usuario posee el rol o privilegio de administrador."""

    @abstractmethod
    def actualizar_estado_bloqueo(
        self,
        usuario: Any,
        *,
        intentos_fallidos: int,
        inicio_ventana: datetime | None,
        bloqueo_hasta: datetime | None,
    ) -> None:
        """Persiste el contador de intentos fallidos, ventana y fecha de bloqueo."""

    @abstractmethod
    def registrar_acceso_exitoso(self, usuario: Any, *, fecha_acceso: datetime) -> None:
        """Reinicia contadores de bloqueo y registra la fecha de último acceso."""
