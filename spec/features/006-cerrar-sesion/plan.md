# 004 · Cerrar sesión (Administrador) — Plan

_Cómo se implementa lo descrito en `spec.md`. Debe respetar la `constitution/`._

## Enfoque

Se implementará **Cerrar sesión (Administrador)** respetando la arquitectura hexagonal (`domain → application → infrastructure / api`), reutilizando el puerto `token_service.py`, `AuditoriaService`, `AuditoriaPermisoMixin` y `TransactionManagerPort`.

En lugar de exponer directamente `TokenBlacklistView` de `simplejwt`, la vista delegará en `LogoutUseCase` para exigir autenticación, comprobar pertenencia del `refresh_token` al usuario autenticado, revocarlo mediante el adaptador de infraestructura y registrar el evento en `Bitacora` respetando las políticas estricta (éxito dentro de `atomic()`) y resiliente (fallo fuera de `atomic()`).

## Implementación

_Pasos técnicos concretos, en orden. Indica los archivos/módulos que se tocan._

1. **Habilitar blacklist de `simplejwt` y migrar tablas** — `core/settings.py`
   - Verificar que `rest_framework_simplejwt.token_blacklist` esté en `INSTALLED_APPS` para habilitar `OutstandingToken` y `BlacklistedToken`.
   - Ejecutar `migrate` para crear las tablas si aún no existen.
   - Confirmar que `ACCESS_TOKEN_LIFETIME` tenga una duración corta (5–15 min).
2. **Ampliar enums de auditoría en dominio** — `seguridad/domain/enums.py` (o ruta actual de `enums.py`)
   Agregar en los `StrEnum` extensibles (sin migraciones):
   - `AccionEvento`: `CERRAR_SESION`
   - `MotivoEvento`: `TOKEN_INVALIDO`, `TOKEN_YA_REVOCADO` *(reutilizando `TipoEvento.USUARIOS`, `EntidadEvento.USUARIOS` y `MotivoEvento.ROL_NO_AUTORIZADO`)*
3. **Definir excepciones de dominio** — `seguridad/domain/exceptions.py`
   Agregar `TokenInvalidoError` y `TokenYaRevocadoError`.
4. **Definir contrato de revocación en el puerto de tokens** — `seguridad/application/ports/token_service.py`
   Confirmar o añadir el método `revocar_refresh_token(refresh_token: str, usuario_id: int) -> None`.
5. **Implementar revocación en el adaptador de infraestructura** — `seguridad/infrastructure/services/token_service.py`
   - Decodificar el token con `RefreshToken(refresh_token)` de `simplejwt`.
   - Verificar que el claim `user_id` del token coincida con `usuario_id` del solicitante; si no coincide o el token es inválido/expirado, lanzar `TokenInvalidoError`.
   - Invocar `token.blacklist()` para insertarlo en `BlacklistedToken` (vinculado a su `OutstandingToken`); si ya estaba revocado, lanzar `TokenYaRevocadoError`.
6. **Implementar el caso de uso de cierre de sesión** — `seguridad/application/use_cases/logout.py`
   Inyectar `token_service`, `auditoria: AuditoriaService` y `transaccion: TransactionManagerPort`. Recibir `refresh_token`, `usuario_id` (y rol si se valida en aplicación) y `contexto: ContextoAuditoria`:
   - Si aplica validar rol en el caso de uso y no es administrador: llamar a `auditoria.registrar_fallo(..., motivo=MotivoEvento.ROL_NO_AUTORIZADO)` fuera de transacción y lanzar `RolNoAutorizadoError`.
   - Ejecutar dentro de `with self.transaccion.atomic():` la llamada a `token_service.revocar_refresh_token(refresh_token, usuario_id)` seguida de `auditoria.registrar_exito(...)` (sin enviar el token en `datos_anteriores`/`datos_nuevos`).
   - Envolver el bloque `atomic()` en `try/except (TokenInvalidoError, TokenYaRevocadoError)` para llamar a `auditoria.registrar_fallo(...)` **fuera** de la transacción con el motivo correspondiente y relanzar la excepción.
7. **Implementar serializer y vista de la API** — `seguridad/api/serializers/logout.py`, `seguridad/api/views/logout.py`
   - Crear `LogoutSerializer` con `refresh = serializers.CharField(required=True, allow_blank=False)`.
   - Crear `LogoutView(AuditoriaPermisoMixin, APIView)` con `permission_classes = [IsAuthenticated]` (y permiso de administrador si existe, configurando `auditoria_tipo_evento`, `auditoria_entidad` y `auditoria_acciones = {"POST": AccionEvento.CERRAR_SESION}`).
   - Inyectar el adaptador de tokens, `self.obtener_auditoria()`, `DjangoTransactionManager()` y pasar `obtener_contexto(request)` al caso de uso.
   - Traducir `TokenInvalidoError` y `TokenYaRevocadoError` a `400 Bad Request` (y `RolNoAutorizadoError` a `403 Forbidden`), devolviendo `200 OK` o `204 No Content` en éxito.
8. **Registrar el endpoint** — `seguridad/api/urls.py`
   Exponer la ruta de cierre de sesión (ej. `auth/logout/`).
9. **Agregar pruebas automatizadas** — `seguridad/tests/`
   - **Unitarias (puertos *mockeados*):** cierre exitoso (`revocar_refresh_token` + `registrar_exito` dentro de `atomic()`), fallo por `TokenInvalidoError`, fallo por `TokenYaRevocadoError`, fallo por `RolNoAutorizadoError` y verificación de que `registrar_fallo` ocurra fuera de `atomic()`.
   - **Integración (endpoint):** sin `access_token` (`401`), sin `refresh` (`400`), logout exitoso con registro efectivo en `BlacklistedToken`, rechazo al reusar el mismo `refresh_token`, rechazo al intentar revocar un `refresh_token` de otro usuario, y verificación de los registros en `bitacora` sin tokens en texto plano.

## Decisiones

_Elecciones de diseño relevantes y su justificación. Alternativas descartadas y por qué._

- **Implementar `LogoutView` + `LogoutUseCase` en lugar de usar `TokenBlacklistView` directamente** — Permite auditar en `Bitacora`, exigir `IsAuthenticated`, verificar propiedad del token y mantener el desacoplamiento de `simplejwt` en `infrastructure/`.
- **Estándar JWT (revocar solo `refresh_token` + expiración corta de `access_token`)** — Mantiene las rutas protegidas *stateless* sin consultas extra en cada request. Se descartó implementar blacklist de `jti` para `access_token` o `token_version` en `Usuario`.
- **Validar coincidencia entre `user_id` del `refresh_token` y el usuario autenticado** — Impide que un usuario autenticado revoque sesiones ajenas.
- **Auditar fallos de token fuera del bloque `atomic()`** — Evita que el rollback de la transacción borre el registro de fallo en `Bitacora`.

## Riesgos

_Qué puede salir mal o requerir cuidado, y cómo se mitiga._

- **Falta de `token_blacklist` en `INSTALLED_APPS` o migraciones sin aplicar** — `RefreshToken.for_user()` no guardaría en `OutstandingToken` y `.blacklist()` fallaría. *Mitigación:* verificar configuración y migraciones en el paso 1 y cubrirlo con pruebas de integración.
- **Rollback accidental de la bitácora de fallo** — Llamar `registrar_fallo` dentro de `atomic()` antes de relanzar la excepción revertiría la inserción. *Mitigación:* capturar la excepción y llamar `registrar_fallo` fuera del bloque `with self.transaccion.atomic():`.
- **Expectativa de `401` inmediato con el `access_token` tras el logout** — Bajo el estándar JWT, el `access_token` sigue siendo válido hasta expirar si no se borra en el cliente. *Mitigación:* mantener `ACCESS_TOKEN_LIFETIME` corto y documentar que el frontend debe limpiar ambos tokens al recibir respuesta exitosa.
- **Crecimiento indefinido de `OutstandingToken` y `BlacklistedToken`** — Los tokens expirados permanecen en base de datos. *Mitigación:* contemplar la ejecución periódica de `python manage.py flushexpiredtokens` en despliegue.