"""Adaptador Django ORM para el repositorio de autenticación."""
from datetime import datetime

from seguridad.application.ports.auth import AuthenticationRepositoryPort
from seguridad.models import Usuario


class DjangoAuthRepository(AuthenticationRepositoryPort):
    """Implementa operaciones de autenticación y bloqueo sobre el modelo Usuario."""

    def obtener_por_username(self, username: str) -> Usuario | None:
        return (
            Usuario.objects.prefetch_related(
                "groups__permissions__content_type",
                "user_permissions__content_type",
            )
            .filter(username=username)
            .first()
        )

    def verificar_password(self, usuario: Usuario, password: str) -> bool:
        return usuario.check_password(password)

    def es_administrador(self, usuario: Usuario) -> bool:
        if usuario.is_superuser:
            return True
        return any(
            grupo.name.strip().lower() == "administrador"
            for grupo in usuario.groups.all()
        )

    def actualizar_estado_bloqueo(
        self,
        usuario: Usuario,
        *,
        intentos_fallidos: int,
        inicio_ventana: datetime | None,
        bloqueo_hasta: datetime | None,
    ) -> None:
        usuario.intentos_fallidos = intentos_fallidos
        usuario.inicio_ventana = inicio_ventana
        usuario.bloqueo_hasta = bloqueo_hasta
        usuario.save(
            update_fields=["intentos_fallidos", "inicio_ventana", "bloqueo_hasta"]
        )

    def registrar_acceso_exitoso(
        self, usuario: Usuario, *, fecha_acceso: datetime
    ) -> None:
        usuario.intentos_fallidos = 0
        usuario.inicio_ventana = None
        usuario.bloqueo_hasta = None
        usuario.last_login = fecha_acceso
        usuario.save(
            update_fields=[
                "intentos_fallidos",
                "inicio_ventana",
                "bloqueo_hasta",
                "last_login",
            ]
        )
