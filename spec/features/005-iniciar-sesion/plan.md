# 003 · Iniciar sesión (Administrador) — Plan

_Cómo se implementa lo descrito en `spec.md`. Debe respetar la `constitution/`._

## Enfoque

Se implementará el caso de uso **Iniciar sesión (Administrador)** siguiendo la arquitectura hexagonal del proyecto (`domain → application → infrastructure / api`) sobre Django y DRF, integrándose con la infraestructura existente de bitácora (`AuditoriaService`, `ContextoAuditoria`, `AuditoriaPermisoMixin`) y transacciones (`TransactionManagerPort` / `DjangoTransactionManager`).

El caso de uso en `application/` coordinará las reglas de negocio —autenticación sin `sucursalId`, verificación de rol administrador, política de bloqueo temporal (5 intentos en ventana de 15 minutos → bloqueo de 15 minutos) y auditoría diferenciada (estricta en éxito dentro de transacción, resiliente en fallo fuera de transacción)— delegando la persistencia de usuario y la emisión de JWT a puertos e implementaciones en `infrastructure/`.

## Implementación

_Pasos técnicos concretos, en orden. Indica los archivos/módulos que se tocan._

1. **Ajustar modelo de usuario y aplicar migraciones pendientes** — `seguridad/models.py`, `seguridad/migrations/`
   Asegurar tipos y valores por defecto en los 3 atributos agregados para permitir migración limpia y estado inicial válido:
   - `inicio_ventana = models.DateTimeField(null=True, blank=True)`
   - `intentos_fallidos = models.IntegerField(default=0)`
   - `bloqueo_hasta = models.DateTimeField(null=True, blank=True)`
   Generar la migración (`makemigrations`) y aplicarla (`migrate`).
2. **Ampliar enums de auditoría en dominio** — `seguridad/domain/enums.py` (o ruta actual de `enums.py`)
   Agregar los valores necesarios en los `StrEnum` extensibles (no genera migraciones porque `Bitacora` no usa `choices`):
   - `TipoEvento`: `USUARIOS`
   - `AccionEvento`: `INICIAR_SESION`
   - `EntidadEvento`: `USUARIOS`
   - `MotivoEvento`: `CREDENCIALES_INVALIDAS`, `USUARIO_INACTIVO`, `USUARIO_BLOQUEADO`, `ROL_NO_AUTORIZADO`
3. **Configurar JWT y parámetros de bloqueo** — `core/settings.py`
   - Configurar la librería de JWT (tiempos de expiración de *access* y *refresh token*, rotación/lista negra si aplica, algoritmo de firma y clave desde variables de entorno).
   - Definir las constantes de la política de bloqueo: máximo de intentos (`5`), duración de ventana (`15` min) y duración de bloqueo (`15` min).
4. **Definir excepciones de dominio** — `seguridad/domain/exceptions.py`
   Crear excepciones explícitas: `CredencialesInvalidasError`, `UsuarioInactivoError`, `UsuarioBloqueadoError` y `RolNoAutorizadoError`.
5. **Definir puertos de aplicación** — `seguridad/application/ports/auth.py`, `seguridad/application/ports/token_service.py`
   - En `auth.py`: declarar la interfaz del repositorio para consultar usuario/credenciales con su rol y permisos, y actualizar los campos de bloqueo (`inicio_ventana`, `intentos_fallidos`, `bloqueo_hasta`). No incluir métodos de bitácora, ya que se reutiliza `BitacoraRepositoryPort` / `AuditoriaService`.
   - En `token_service.py`: declarar la interfaz para generar pares de tokens JWT y revocarlos.
6. **Implementar adaptadores de infraestructura** — `seguridad/infrastructure/repositories/auth.py`, `seguridad/infrastructure/services/token_service.py`
   - Implementar el repositorio de autenticación contra el ORM de Django cumpliendo `auth.py`.
   - Implementar el servicio concreto de generación y revocación de JWT cumpliendo `token_service.py`.
7. **Implementar el caso de uso de inicio de sesión** — `seguridad/application/use_cases/login.py`
   Inyectar `auth_repo`, `token_service`, `auditoria: AuditoriaService` y `transaccion: TransactionManagerPort`. Recibir `username`, `password` y `contexto: ContextoAuditoria` (proveniente de `obtener_contexto(request)`):
   - **Preparación de contexto:** Dado que en login `request.user` es anónimo (`usuario_id=None`), construir una copia enriquecida de `ContextoAuditoria` preservando `ip` y `origen=OrigenEvento.WEB`, manteniendo `sucursal_id=None` y `sucursal_nombre=None` (login global de administrador).
   - **Usuario inexistente:** Enriquecer contexto con `usuario_id=None` y `usuario_nombre=username`. Llamar a `self.auditoria.registrar_fallo(..., motivo=MotivoEvento.CREDENCIALES_INVALIDAS)` fuera de transacción y lanzar `CredencialesInvalidasError`.
   - **Validaciones de estado/rol/bloqueo** (enriqueciendo contexto con `usuario_id` y `usuario_nombre` del usuario encontrado):
     - Si está inactivo → `registrar_fallo(..., motivo=MotivoEvento.USUARIO_INACTIVO)` y lanzar `UsuarioInactivoError`.
     - Si no tiene rol de administrador → `registrar_fallo(..., motivo=MotivoEvento.ROL_NO_AUTORIZADO)` y lanzar `RolNoAutorizadoError`.
     - Si `bloqueo_hasta` es vigente (`bloqueo_hasta > now`) → `registrar_fallo(..., motivo=MotivoEvento.USUARIO_BLOQUEADO)` y lanzar `UsuarioBloqueadoError`.
   - **Contraseña incorrecta (fuera de cualquier `atomic()` que haga rollback al lanzar excepción):**
     - Si `inicio_ventana` es `None` o pasaron más de 15 minutos desde `inicio_ventana`: reiniciar ventana (`inicio_ventana = now`, `intentos_fallidos = 1`, `bloqueo_hasta = None`).
     - Si sigue dentro de los 15 minutos: incrementar `intentos_fallidos += 1`.
     - Si `intentos_fallidos >= 5`: fijar `bloqueo_hasta = now + 15 minutos`.
     - Persistir el nuevo estado del usuario en `auth_repo`.
     - Llamar a `self.auditoria.registrar_fallo(...)` con `MotivoEvento.USUARIO_BLOQUEADO` (si este intento activó el bloqueo) o `MotivoEvento.CREDENCIALES_INVALIDAS`, y lanzar la excepción correspondiente.
   - **Contraseña válida (política estricta):**
     - Dentro de `with self.transaccion.atomic():`, reiniciar `intentos_fallidos = 0`, `inicio_ventana = None`, `bloqueo_hasta = None` en `auth_repo` y llamar a `self.auditoria.registrar_exito(...)` con el `ContextoAuditoria` enriquecido del administrador (sin `datos_anteriores`/`datos_nuevos` con credenciales).
     - Emitir el par de tokens JWT mediante `token_service` y retornar tokens junto con los datos de usuario, rol y permisos.
8. **Implementar serializers y vista de la API** — `seguridad/api/serializers/login.py`, `seguridad/api/views/login.py`
   - Crear serializer de entrada (`username`, `password`) y serializer de salida.
   - Crear la vista heredando `AuditoriaPermisoMixin` antes que `APIView` (`class LoginView(AuditoriaPermisoMixin, APIView):`), con permiso público (`AllowAny`) al ser el punto de entrada.
   - Instanciar/inyectar `auditoria = self.obtener_auditoria()`, `transaccion = DjangoTransactionManager()` y pasar `contexto = obtener_contexto(request)` al ejecutar el caso de uso.
   - Traducir excepciones de dominio a códigos HTTP (`400`, `401`, `403`) y devolver `200 OK` en éxito.
9. **Registrar el endpoint** — `seguridad/api/urls.py`, `core/urls.py`
   Exponer la ruta del endpoint de login en `seguridad/api/urls.py` e incluir las rutas de `seguridad` en `core/urls.py` (si aún no están incluidas).
10. **Agregar pruebas automatizadas** — `seguridad/tests/`
    - **Unitarias (puertos *mockeados*):** camino feliz, usuario inexistente, contraseña incorrecta, usuario inactivo, usuario sin rol administrador, bloqueo vigente, activación de bloqueo al 5.º intento en 15 min, reinicio de ventana tras expirar 15 min, desbloqueo tras expirar los 15 min de bloqueo, limpieza de contadores en éxito, y verificación de llamadas correctas a `registrar_exito` (dentro de `atomic`) y `registrar_fallo` (fuera de `atomic` con `ContextoAuditoria` enriquecido).
    - **Integración (endpoint):** códigos HTTP, estructura del JWT, persistencia real de los 3 campos de bloqueo y creación efectiva de registros en la tabla `bitacora` (tanto en `EXITOSO` como en `FALLIDO` con `ip`, `origen=WEB` y `sucursal=None`).

## Decisiones

_Elecciones de diseño relevantes y su justificación. Alternativas descartadas y por qué._

- **Reutilizar `AuditoriaService` y `TransactionManagerPort` existentes en lugar de auditar desde `auth.py`** — Mantiene una única fuente de verdad para la bitácora y respeta las políticas estricta (éxito) y resiliente (fallo) ya definidas en el proyecto.
- **Enriquecer `ContextoAuditoria` dentro del caso de uso** — En login el usuario llega anónimo en `request.user`, por lo que `obtener_contexto(request)` solo aporta `ip` y `origen=WEB`. Completar `usuario_id` y `usuario_nombre` en `login.py` garantiza trazabilidad sin acoplar la vista a consultas de base de datos.
- **Separar el puerto de persistencia (`auth.py`) del puerto de tokens (`token_service.py`)** — Mantiene responsabilidad única y desacopla la librería JWT de la base de datos.
- **Orquestar el login en un caso de uso propio en lugar de extender `TokenObtainPairView`** — Permite aplicar las reglas de bloqueo temporal, validación de rol administrador y auditoría sin depender del framework HTTP.
- **Centralizar límites de bloqueo (5 intentos, ventana de 15 min, bloqueo de 15 min) en `core/settings.py`** — Evita números mágicos en `login.py` y facilita pruebas y ajustes por entorno.

## Riesgos

_Qué puede salir mal o requerir cuidado, y cómo se mitiga._

- **Rollback accidental de intentos fallidos y bitácora de fallo** — Si la actualización de `intentos_fallidos`/`bloqueo_hasta` o la llamada a `registrar_fallo` quedan dentro de un bloque `with self.transaccion.atomic():` que luego lanza `CredencialesInvalidasError`, Django revertirá ambos cambios y el bloqueo nunca se aplicará. *Mitigación:* ejecutar el incremento de intentos y `registrar_fallo` fuera del bloque `atomic()` que lanza la excepción.
- **Migración pendiente con campos no nulos en tabla existente** — Puede fallar al migrar si ya existen usuarios. *Mitigación:* definir `null=True, blank=True` en `inicio_ventana` y `bloqueo_hasta`, y `default=0` en `intentos_fallidos` antes de `makemigrations`.
- **Inconsistencias de zona horaria al calcular ventanas de 15 minutos** — Comparar fechas *naive* con *aware* lanza `TypeError`. *Mitigación:* usar siempre `django.utils.timezone.now()`.
- **Enumeración de usuarios mediante mensajes de error** — Diferenciar "usuario no existe" de "contraseña incorrecta" expone cuentas válidas. *Mitigación:* responder siempre `401` con mensaje genérico en HTTP, registrando el detalle real únicamente en `Bitacora`.
- **Exposición accidental de contraseñas** — Incluir `password` en `datos_nuevos`, logs o respuestas. *Mitigación:* nunca serializar ni enviar el campo `password` a `AuditoriaService` ni a los serializers de salida.