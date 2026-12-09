"""Serializer HTTP para el cierre de sesión."""
from rest_framework import serializers


class LogoutSerializer(serializers.Serializer):
    """Valida el refresh token enviado para cerrar sesión."""

    refresh = serializers.CharField(
        required=True,
        allow_blank=False,
        write_only=True,
        trim_whitespace=True,
    )
