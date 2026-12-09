"""Pruebas de integración para el endpoint de cierre de sesión de administradores."""
from django.contrib.auth.models import Group
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from seguridad.domain.enums import (
    AccionEvento,
    EntidadEvento,
    MotivoEvento,
    OrigenEvento,
    ResultadoEvento,
    TipoEvento,
)
from seguridad.models import Bitacora, Usuario


class LogoutAPITests(APITestCase):
    URL = "/api/seguridad/logout/"

    def setUp(self):
        self.rol_admin = Group.objects.create(name="administrador")
        self.rol_cajero = Group.objects.create(name="cajero")

        self.admin = Usuario.objects.create_user(
            username="admin_logout",
            password="PasswordSeguro123!",
            documento_identidad="20000001",
            departamento_sigla="SC",
        )
        self.admin.groups.add(self.rol_admin)

        self.otro_admin = Usuario.objects.create_user(
            username="otro_admin",
            password="PasswordSeguro123!",
            documento_identidad="20000002",
            departamento_sigla="LP",
        )
        self.otro_admin.groups.add(self.rol_admin)

        self.cajero = Usuario.objects.create_user(
            username="cajero_logout",
            password="PasswordSeguro123!",
            documento_identidad="20000003",
            departamento_sigla="CB",
        )
        self.cajero.groups.add(self.rol_cajero)

    def _emitir_tokens(self, usuario: Usuario) -> tuple[str, str]:
        refresh = RefreshToken.for_user(usuario)
        return str(refresh.access_token), str(refresh)

    def test_requiere_autenticacion_valida(self):
        response = self.client.post(self.URL, {"refresh": "algo"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.credentials(HTTP_AUTHORIZATION="Bearer token-invalido")
        response_invalido = self.client.post(
            self.URL, {"refresh": "algo"}, format="json"
        )
        self.assertEqual(response_invalido.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(Bitacora.objects.count(), 0)

    def test_validacion_refresh_obligatorio_y_no_vacio(self):
        access, _ = self._emitir_tokens(self.admin)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        resp_faltante = self.client.post(self.URL, {}, format="json")
        resp_vacio = self.client.post(self.URL, {"refresh": ""}, format="json")

        self.assertEqual(resp_faltante.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp_vacio.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Bitacora.objects.count(), 0)

    def test_logout_exitoso_revoca_refresh_y_registra_bitacora_sin_tokens(self):
        access, refresh = self._emitir_tokens(self.admin)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.post(
            self.URL,
            {"refresh": refresh},
            format="json",
            REMOTE_ADDR="10.10.0.25",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(
            BlacklistedToken.objects.filter(token__user=self.admin).exists()
        )

        bitacora = Bitacora.objects.get()
        self.assertEqual(bitacora.tipo_evento, TipoEvento.USUARIOS.value)
        self.assertEqual(bitacora.accion, AccionEvento.CERRAR_SESION.value)
        self.assertEqual(bitacora.resultado, ResultadoEvento.EXITOSO.value)
        self.assertEqual(bitacora.entidad, EntidadEvento.USUARIOS.value)
        self.assertEqual(bitacora.usuario_id, self.admin.id)
        self.assertIsNone(bitacora.sucursal_id)
        self.assertEqual(bitacora.origen, OrigenEvento.WEB.value)
        self.assertEqual(bitacora.ip, "10.10.0.25")
        self.assertIsNone(bitacora.datos_anteriores)
        self.assertIsNone(bitacora.datos_nuevos)
        self.assertNotIn(access, str(bitacora.__dict__))
        self.assertNotIn(refresh, str(bitacora.__dict__))

        # Reusar el mismo refresh token debe ser rechazado
        resp_reuso = self.client.post(self.URL, {"refresh": refresh}, format="json")
        self.assertEqual(resp_reuso.status_code, status.HTTP_400_BAD_REQUEST)

        ultimo = Bitacora.objects.order_by("created_at").last()
        self.assertEqual(ultimo.resultado, ResultadoEvento.FALLIDO.value)
        self.assertEqual(ultimo.motivo, MotivoEvento.TOKEN_YA_REVOCADO.value)

    def test_rechaza_token_invalido_y_token_de_otro_usuario(self):
        access_admin, _ = self._emitir_tokens(self.admin)
        _, refresh_otro = self._emitir_tokens(self.otro_admin)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_admin}")

        resp_malformado = self.client.post(
            self.URL, {"refresh": "no-es-un-jwt"}, format="json"
        )
        resp_ajeno = self.client.post(
            self.URL, {"refresh": refresh_otro}, format="json"
        )

        self.assertEqual(resp_malformado.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp_ajeno.status_code, status.HTTP_400_BAD_REQUEST)
        # El refresh token del otro usuario NO debe quedar en lista negra
        self.assertFalse(
            BlacklistedToken.objects.filter(token__user=self.otro_admin).exists()
        )

        motivos = list(
            Bitacora.objects.order_by("created_at").values_list("motivo", flat=True)
        )
        self.assertEqual(
            motivos,
            [
                MotivoEvento.TOKEN_INVALIDO.value,
                MotivoEvento.TOKEN_INVALIDO.value,
            ],
        )

    def test_usuario_sin_rol_admin_es_rechazado(self):
        access_cajero, refresh_cajero = self._emitir_tokens(self.cajero)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_cajero}")

        response = self.client.post(
            self.URL, {"refresh": refresh_cajero}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(
            BlacklistedToken.objects.filter(token__user=self.cajero).exists()
        )
        bitacora = Bitacora.objects.get()
        self.assertEqual(bitacora.resultado, ResultadoEvento.FALLIDO.value)
        self.assertEqual(bitacora.motivo, MotivoEvento.ROL_NO_AUTORIZADO.value)
