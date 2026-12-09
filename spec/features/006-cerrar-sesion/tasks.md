# 004 · Cerrar sesión (Administrador) — Tareas

_Checklist accionable derivada del `plan.md`. Tareas pequeñas y concretas; marca `[x]` al completarlas._

### Configuración y dominio

- [x] Verificar que `rest_framework_simplejwt.token_blacklist` esté en `INSTALLED_APPS` (`core/settings.py`) y ejecutar `migrate`.
- [x] Confirmar que `ACCESS_TOKEN_LIFETIME` en `core/settings.py` tenga una duración corta (5–15 min).
- [x] Agregar `AccionEvento.CERRAR_SESION`, `MotivoEvento.TOKEN_INVALIDO` y `MotivoEvento.TOKEN_YA_REVOCADO` en `enums.py`.
- [x] Crear `TokenInvalidoError` y `TokenYaRevocadoError` en `seguridad/domain/exceptions.py`.

### Puertos e infraestructura

- [x] Confirmar/definir `revocar_refresh_token(refresh_token, usuario_id)` en `seguridad/application/ports/token_service.py`.
- [x] Implementar `revocar_refresh_token` en `seguridad/infrastructure/services/token_service.py` validando `user_id`, llamando a `.blacklist()` y traduciendo errores de `simplejwt` a `TokenInvalidoError` / `TokenYaRevocadoError`.

### Caso de uso y API

- [x] Implementar `LogoutUseCase` en `seguridad/application/use_cases/logout.py` con `revocar_refresh_token` + `auditoria.registrar_exito` dentro de `atomic()`, y `auditoria.registrar_fallo` fuera de `atomic()` ante errores de token o rol.
- [x] Crear `LogoutSerializer` en `seguridad/api/serializers/logout.py`.
- [x] Implementar `LogoutView(AuditoriaPermisoMixin, APIView)` en `seguridad/api/views/logout.py` con `IsAuthenticated`, pasando `obtener_auditoria()`, `DjangoTransactionManager()` y `obtener_contexto(request)`, y mapeando excepciones de dominio a códigos HTTP.
- [x] Registrar la ruta de logout en `seguridad/api/urls.py`.

### Pruebas y cierre

- [x] Escribir pruebas unitarias de `logout.py` con puertos *mockeados* (éxito, token inválido, token ya revocado, rol no autorizado y política estricta/resiliente de bitácora).
- [x] Escribir pruebas de integración del endpoint (`401` sin auth, `400` sin `refresh`, éxito con registro en `BlacklistedToken`, rechazo al reusar el `refresh`, rechazo con token de otro usuario y verificación de `bitacora` sin tokens en texto plano).
- [x] Ejecutar la suite completa de pruebas y comprobar que no haya regresiones.
- [x] Validar contra todos los criterios de aceptación de `spec.md`.
- [x] Mover la feature a "Hecho" en `../../constitution/roadmap.md`.

## Mantenimiento (checklist recurrente)

_Pasos a repetir cada vez que se toque esta feature en el futuro._

- [ ] Confirmar que `datos_anteriores`/`datos_nuevos` de `AuditoriaService` y los logs nunca registren `access_token` ni `refresh_token`.
- [ ] Programar o verificar la limpieza periódica de tokens expirados mediante `python manage.py flushexpiredtokens` en producción.