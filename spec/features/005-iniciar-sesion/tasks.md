# 003 · Iniciar sesión (Administrador) — Tareas

_Checklist accionable derivada del `plan.md`. Tareas pequeñas y concretas; marca `[x]` al completarlas._

### Modelo, configuración y dominio

- [x] Verificar y ajustar los 3 campos de bloqueo en `seguridad/models.py` (`inicio_ventana` y `bloqueo_hasta` con `null=True, blank=True`; `intentos_fallidos` con `default=0`).
- [x] Generar y aplicar la migración pendiente (`makemigrations` y `migrate`) verificando que no falle con datos existentes.
- [x] Ampliar los `StrEnum` en `enums.py` (`TipoEvento.USUARIOS`, `AccionEvento.INICIAR_SESION`, `EntidadEvento.USUARIOS` y `MotivoEvento`: `CREDENCIALES_INVALIDAS`, `USUARIO_INACTIVO`, `USUARIO_BLOQUEADO`, `ROL_NO_AUTORIZADO`).
- [x] Configurar JWT (tiempos de expiración, algoritmo, claves por variables de entorno) y las constantes de bloqueo (`5` intentos, ventana de `15` min, bloqueo de `15` min) en `core/settings.py`.
- [x] Crear las excepciones de dominio (`CredencialesInvalidasError`, `UsuarioInactivoError`, `UsuarioBloqueadoError`, `RolNoAutorizadoError`) en `seguridad/domain/exceptions.py`.

### Puertos e infraestructura

- [x] Definir el puerto de repositorio de autenticación (consulta de usuario/rol/permisos y actualización de campos de bloqueo) en `seguridad/application/ports/auth.py`.
- [x] Definir el puerto de emisión y revocación de JWT en `seguridad/application/ports/token_service.py`.
- [x] Implementar el repositorio de autenticación con ORM de Django en `seguridad/infrastructure/repositories/auth.py`.
- [x] Implementar el servicio concreto de generación y revocación de JWT en `seguridad/infrastructure/services/token_service.py`.

### Caso de uso y API

- [x] Implementar el caso de uso en `seguridad/application/use_cases/login.py` inyectando `auth_repo`, `token_service`, `AuditoriaService` y `TransactionManagerPort`.
- [x] Implementar la lógica de ventana/bloqueo (5 intentos en 15 min → bloqueo de 15 min) y `registrar_fallo` **fuera** de bloques `atomic()` que propaguen excepciones, enriqueciendo `ContextoAuditoria` con `usuario_id`/`usuario_nombre`, `ip` y `sucursal=None`.
- [x] Implementar el flujo de éxito en `login.py`: limpiar contadores de bloqueo y llamar a `registrar_exito` **dentro** de `with self.transaccion.atomic():`, luego emitir y devolver JWT + perfil/rol/permisos.
- [x] Crear los serializers de entrada (`username`, `password`) y salida en `seguridad/api/serializers/login.py`.
- [x] Implementar `LoginView(AuditoriaPermisoMixin, APIView)` en `seguridad/api/views/login.py` con permiso público, pasando `obtener_auditoria()`, `DjangoTransactionManager()` y `obtener_contexto(request)`, y mapeando excepciones de dominio a códigos HTTP (`400`, `401`, `403`).
- [x] Registrar la ruta del endpoint en `seguridad/api/urls.py` e incluirla en `core/urls.py` (si aún no está incluida).

### Pruebas y cierre

- [x] Escribir pruebas unitarias del caso de uso en `seguridad/tests/` cubriendo: login exitoso, usuario inexistente, contraseña incorrecta, usuario inactivo, rol no administrador, bloqueo vigente, bloqueo al 5.º fallo en 15 min, reinicio de ventana tras 15 min, desbloqueo tras 15 min, limpieza en éxito y llamadas a `registrar_exito`/`registrar_fallo`.
- [x] Escribir pruebas de integración del endpoint verificando códigos HTTP, estructura del JWT, actualización de los 3 campos de bloqueo y registros creados en la tabla `bitacora` (`EXITOSO` y `FALLIDO`, sin exponer contraseñas).
- [x] Ejecutar toda la suite de pruebas y verificar que pase sin regresiones.
- [x] Actualizar documentación de endpoints / variables de entorno (`.env.example` si se agregaron variables JWT) si aplica.
- [x] Validar contra todos los criterios de aceptación de `spec.md`.
- [x] Mover la feature a "Hecho" en `../../constitution/roadmap.md`.

## Mantenimiento (checklist recurrente)

_Pasos a repetir cada vez que se toque esta feature en el futuro._

- [ ] Verificar que cualquier nuevo motivo de rechazo en `login.py` tenga su valor correspondiente en `MotivoEvento` (`enums.py`) y quede cubierto por pruebas de bitácora.
- [ ] Confirmar que ningún cambio en serializers, logs o `datos_nuevos` de `AuditoriaService` exponga `password` en texto plano ni revele si un `username` existe.
- [ ] Confirmar que los fallos de autenticación sigan actualizando `intentos_fallidos`/`bloqueo_hasta` y registrando en bitácora fuera de bloques `atomic()` que hagan rollback.