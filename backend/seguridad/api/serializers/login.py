"""Serializers HTTP para el inicio de sesión de administradores."""
from rest_framework import serializers

from seguridad.models import Usuario


class LoginEntradaSerializer(serializers.Serializer):
    """Valida las credenciales de entrada para iniciar sesión."""

    username = serializers.CharField(max_length=150, trim_whitespace=True)
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class UsuarioAutenticadoSerializer(serializers.ModelSerializer):
    """Representa el perfil, roles y permisos del usuario autenticado."""

    debe_cambiar_password = serializers.BooleanField(
        source="debe_Cambiar_password", read_only=True
    )
    roles = serializers.SlugRelatedField(
        source="groups", many=True, read_only=True, slug_field="name"
    )
    permisos = serializers.SerializerMethodField()

    class Meta:
        model = Usuario
        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "email",
            "debe_cambiar_password",
            "is_superuser",
            "roles",
            "permisos",
        ]

    def get_permisos(self, obj: Usuario) -> list[str]:
        return sorted(obj.get_all_permissions())


class LoginSalidaSerializer(serializers.Serializer):
    """Estructura de respuesta al completar un inicio de sesión exitoso."""

    access = serializers.CharField(read_only=True)
    refresh = serializers.CharField(read_only=True)
    usuario = UsuarioAutenticadoSerializer(read_only=True)
