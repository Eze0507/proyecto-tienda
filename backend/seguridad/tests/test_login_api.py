"""Pruebas de integración para el endpoint de inicio de sesión de administradores."""
from datetime import timedelta

from django.contrib.auth.models import Group, Permission
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from seguridad.domain.enums import (
    AccionEvento,
    EntidadEvento,
    MotivoEvento,
    OrigenEvento,
    ResultadoEvento,
    TipoEvento,
)
from seguridad.models import Bitacora, Usuario


class LoginAPITests(APITestCase):
    URL = "/api/seguridad/login/"

    def setUp(self):
        self.rol_admin = Group.objects.create(name="administrador")
        permiso_ver_roles = Permission.objects.get(codename="view_group")
        self.rol_admin.permissions.add(permiso_ver_roles)

        self.rol_cajero = Group.objects.create(name="cajero")

        self.admin = Usuario.objects.create_user(
            username="admin_web",
            password="PasswordSeguro123!",
            documento_identidad="10000001",
            departamento_sigla="SC",
            first_name="Carlos",
            last_name="Admin",
            intentos_fallidos=2,
            inicio_ventana=timezone.now() - timedelta(minutes=2),
        )
        self.admin.groups.add(self.rol_admin)

        self.superadmin = Usuario.objects.create_superuser(
            username="superadmin",
            password="SuperPassword123!",
            documento_identidad="10000002",
            departamento_sigla="LP",
        )

        self.cajero = Usuario.objects.create_user(
            username="cajero1",
            password="PasswordSeguro123!",
            documento_identidad="10000003",
            departamento_sigla="CB",
        )
        self.cajero.groups.add(self.rol_cajero)

        self.inactivo = Usuario.objects.create_user(
            username="inactivo1",
            password="PasswordSeguro123!",
            documento_identidad="10000004",
            departamento_sigla="OR",
            is_active=False,
        )
        self.inactivo.groups.add(self.rol_admin)

    def test_login_exitoso_administrador_devuelve_jwt_y_audita(self):
        response = self.client.post(
            self.URL,
            {"username": "admin_web", "password": "PasswordSeguro123!"},
            format="json",
            REMOTE_ADDR="10.0.0.15",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertNotIn("password", response.data["usuario"])
        self.assertNotIn("PasswordSeguro123!", str(response.data))

        usuario_data = response.data["usuario"]
        self.assertEqual(usuario_data["username"], "admin_web")
        self.assertEqual(usuario_data["roles"], ["administrador"])
        self.assertIn("auth.view_group", usuario_data["permisos"])

        self.admin.refresh_from_db()
        self.assertEqual(self.admin.intentos_fallidos, 0)
        self.assertIsNone(self.admin.inicio_ventana)
        self.assertIsNone(self.admin.bloqueo_hasta)

        bitacora = Bitacora.objects.get()
        self.assertEqual(bitacora.tipo_evento, TipoEvento.USUARIOS.value)
        self.assertEqual(bitacora.accion, AccionEvento.INICIAR_SESION.value)
        self.assertEqual(bitacora.resultado, ResultadoEvento.EXITOSO.value)
        self.assertEqual(bitacora.entidad, EntidadEvento.USUARIOS.value)
        self.assertEqual(bitacora.usuario_id, self.admin.id)
        self.assertIsNone(bitacora.sucursal_id)
        self.assertEqual(bitacora.origen, OrigenEvento.WEB.value)
        self.assertEqual(bitacora.ip, "10.0.0.15")
        self.assertIsNone(bitacora.datos_anteriores)
        self.assertIsNone(bitacora.datos_nuevos)

        # El JWT emitido debe autenticar en endpoints protegidos
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {response.data['access']}"
        )
        roles_response = self.client.get("/api/seguridad/roles/")
        self.assertEqual(roles_response.status_code, status.HTTP_200_OK)

    def test_login_exitoso_superusuario_e_ignora_bearer_invalido_previo(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer token-expirado")
        response = self.client.post(
            self.URL,
            {"username": "superadmin", "password": "SuperPassword123!"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["usuario"]["is_superuser"])

    def test_validacion_campos_obligatorios(self):
        response = self.client.post(self.URL, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("username", response.data)
        self.assertIn("password", response.data)
        self.assertEqual(Bitacora.objects.count(), 0)

    def test_credenciales_invalidas_no_revelan_existencia_de_usuario(self):
        resp_no_existe = self.client.post(
            self.URL,
            {"username": "no_existe", "password": "PasswordMala!"},
            format="json",
        )
        resp_pass_mala = self.client.post(
            self.URL,
            {"username": "admin_web", "password": "PasswordMala!"},
            format="json",
        )

        self.assertEqual(resp_no_existe.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(resp_pass_mala.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(resp_no_existe.data["detail"], resp_pass_mala.data["detail"])

        registros = list(Bitacora.objects.order_by("created_at"))
        self.assertEqual(len(registros), 2)
        self.assertIsNone(registros[0].usuario_id)
        self.assertEqual(registros[0].usuario_nombre, "no_existe")
        self.assertEqual(registros[0].motivo, MotivoEvento.CREDENCIALES_INVALIDAS.value)
        self.assertEqual(registros[1].usuario_id, self.admin.id)
        self.assertEqual(registros[1].motivo, MotivoEvento.CREDENCIALES_INVALIDAS.value)

    def test_usuario_inactivo_y_rol_no_autorizado_son_rechazados(self):
        resp_inactivo = self.client.post(
            self.URL,
            {"username": "inactivo1", "password": "PasswordSeguro123!"},
            format="json",
        )
        resp_cajero = self.client.post(
            self.URL,
            {"username": "cajero1", "password": "PasswordSeguro123!"},
            format="json",
        )

        self.assertEqual(resp_inactivo.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(resp_cajero.status_code, status.HTTP_403_FORBIDDEN)

        motivos = list(
            Bitacora.objects.order_by("created_at").values_list("motivo", flat=True)
        )
        self.assertEqual(
            motivos,
            [
                MotivoEvento.USUARIO_INACTIVO.value,
                MotivoEvento.ROL_NO_AUTORIZADO.value,
            ],
        )

    def test_bloqueo_al_quinto_intento_fallido_en_bd_real(self):
        self.admin.intentos_fallidos = 0
        self.admin.inicio_ventana = None
        self.admin.save(update_fields=["intentos_fallidos", "inicio_ventana"])

        for _ in range(4):
            resp = self.client.post(
                self.URL,
                {"username": "admin_web", "password": "Incorrecta"},
                format="json",
            )
            self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

        resp_quinto = self.client.post(
            self.URL,
            {"username": "admin_web", "password": "Incorrecta"},
            format="json",
        )
        self.assertEqual(resp_quinto.status_code, status.HTTP_403_FORBIDDEN)

        self.admin.refresh_from_db()
        self.assertEqual(self.admin.intentos_fallidos, 5)
        self.assertIsNotNone(self.admin.bloqueo_hasta)

        # Incluso con la contraseña correcta sigue bloqueado
        resp_bloqueado = self.client.post(
            self.URL,
            {"username": "admin_web", "password": "PasswordSeguro123!"},
            format="json",
        )
        self.assertEqual(resp_bloqueado.status_code, status.HTTP_403_FORBIDDEN)

        ultimos_motivos = list(
            Bitacora.objects.order_by("created_at").values_list("motivo", flat=True)
        )
        self.assertEqual(
            ultimos_motivos[-2:],
            [
                MotivoEvento.USUARIO_BLOQUEADO.value,
                MotivoEvento.USUARIO_BLOQUEADO.value,
            ],
        )
