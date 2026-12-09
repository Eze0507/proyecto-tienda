# 004 · Cerrar sesión (Administrador)

**Estado:** implementado ✅

## Qué hace

Permite que un usuario administrador autenticado en la aplicación web finalice voluntariamente su sesión. Al confirmar el cierre, el sistema revoca su `refresh_token` para impedir la emisión de nuevos tokens de acceso y registra la operación en la bitácora de auditoría.

Bajo el estándar JWT adoptado, el cliente web elimina tanto el `access_token` como el `refresh_token` tras recibir la confirmación, mientras que el `access_token` vigente caduca por su expiración natural de corta duración.

## Por qué

Evita que una sesión administrativa cerrada pueda renovarse posteriormente si el `refresh_token` queda expuesto o comprometido, y completa la trazabilidad del ciclo de vida de la sesión en la bitácora de seguridad.

## Criterios de aceptación

_Condiciones verificables que deben cumplirse para dar la feature por terminada. Redacta cada una de forma que se pueda comprobar con un sí/no. Marca `[x]` al cumplirse._

- [x] Un usuario administrador autenticado que envía un `refresh_token` válido y perteneciente a su propia cuenta recibe confirmación exitosa de cierre de sesión.
- [x] Una vez cerrada la sesión, cualquier intento posterior de utilizar ese `refresh_token` (para renovar sesión o volver a cerrar sesión) es rechazado.
- [x] Si la petición llega sin autenticación válida (`access_token` ausente, inválido o expirado), el sistema la rechaza como no autenticada.
- [x] Si el campo `refresh` falta en la solicitud o está vacío, el sistema rechaza la petición con error de validación.
- [x] Si el `refresh_token` enviado es inválido, expirado, ya fue revocado o pertenece a otro usuario, la operación es rechazada y queda registrada en bitácora como fallo.
- [x] Si un usuario autenticado sin rol de administrador intenta ejecutar el cierre de sesión web, el acceso es rechazado.
- [x] Todo cierre de sesión exitoso genera un registro en la bitácora con origen web, usuario autenticado, IP de origen, sin sucursal asociada y resultado exitoso; si el guardado en bitácora falla, la revocación no queda en estado inconsistente.
- [x] Todo intento fallido por token inválido, ya revocado o ajeno genera un registro en la bitácora con resultado fallido y motivo específico, sin que un fallo al auditar oculte la respuesta de error.
- [x] Ni el `access_token` ni el `refresh_token` se guardan en texto plano en la bitácora ni en logs.

## Fuera de alcance

_Lo que esta feature NO incluye, para evitar que crezca. Si algo se difiere, enlaza a dónde (roadmap/backlog)._

- **Validación de caja abierta para cajeros** — Corresponde a la aplicación POS de escritorio y se implementará en su propia feature.
- **Revocación inmediata del `access_token` antes de su expiración (blacklist de `jti` o `token_version`)** — Se mantiene el estándar JWT con `access_token` de vida corta y borrado en el frontend.
- **Cierre de sesión en todos los dispositivos** — Fuera de este alcance.
- **Rotación automática de `refresh_token` y endpoint de renovación (`/refresh`)** — Se tratarán en otra feature.
- **Interfaz gráfica (botón de logout, modal de confirmación y limpieza de tokens en navegador)** — Este alcance cubre únicamente el backend y la API.