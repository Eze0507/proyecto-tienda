# 003 · Iniciar sesión (Administrador)

**Estado:** implementado ✅

## Qué hace

Permite que un usuario administrador registrado se autentique desde el entorno web ingresando sus credenciales (`username` y `password`) para acceder a la gestión e información general de todas las sucursales, sin requerir `sucursalId`.

Si las credenciales son válidas, la cuenta está activa, no tiene un bloqueo temporal vigente y el usuario cuenta con rol de administrador, el sistema concede acceso devolviendo su sesión autenticada junto con la información de su perfil, rol y permisos. Además, cada intento de inicio de sesión (exitoso o fallido) queda registrado en la bitácora de auditoría con su origen, dirección IP, resultado y motivo.

## Por qué

Es el punto de entrada obligatorio para identificar a los administradores antes de consultar o gestionar la información global de las sucursales. Garantiza que solo personal autorizado acceda al entorno administrativo, protege las cuentas ante fuerza bruta mediante bloqueo temporal y asegura trazabilidad auditable de cada acceso o intento fallido.

## Criterios de aceptación

_Condiciones verificables que deben cumplirse para dar la feature por terminada. Redacta cada una de forma que se pueda comprobar con un sí/no. Marca `[x]` al cumplirse._

- [x] Un usuario administrador activo y sin bloqueo vigente recibe acceso exitoso con sus credenciales de sesión y datos de usuario/rol/permisos al enviar `username` y `password` válidos, sin requerir `sucursalId`.
- [x] Al ingresar un `username` inexistente o una contraseña incorrecta, el acceso es rechazado con un error genérico de credenciales inválidas sin revelar cuál de los dos datos falló.
- [x] Si el usuario está inactivo, el acceso es rechazado aunque la contraseña sea correcta.
- [x] Si un usuario sin rol de administrador (por ejemplo, un cajero) intenta autenticarse por este medio, el acceso es rechazado.
- [x] Si faltan campos obligatorios o tienen formato inválido en la solicitud, el sistema rechaza la petición indicando los errores de validación.
- [x] Si el usuario tiene un bloqueo temporal vigente, el acceso es rechazado hasta que transcurran los 15 minutos de bloqueo.
- [x] Al acumular 5 intentos fallidos dentro de una ventana de 15 minutos, la cuenta queda bloqueada temporalmente por 15 minutos; si la ventana anterior de 15 minutos ya expiró, el conteo se reinicia desde 1.
- [x] Tras un inicio de sesión exitoso, se reinician a su estado limpio el contador de intentos fallidos, el inicio de ventana y cualquier bloqueo previo.
- [x] Todo inicio de sesión exitoso genera un registro en bitácora con origen web, usuario autenticado, IP de origen, sin sucursal asociada y resultado exitoso; si el registro en bitácora falla, la operación no debe dejar cambios inconsistentes.
- [x] Todo intento fallido (credenciales inválidas, usuario inactivo, bloqueado o rol no autorizado) genera un registro en bitácora con origen web, el usuario identificado (o el `username` intentado si no existe), IP de origen, resultado fallido y motivo específico, sin que un error al auditar oculte la respuesta de rechazo.
- [x] Las contraseñas se verifican únicamente contra su representación protegida (*hash*) y nunca aparecen en respuestas, logs ni bitácoras.

## Fuera de alcance

_Lo que esta feature NO incluye, para evitar que crezca. Si algo se difiere, enlaza a dónde (roadmap/backlog)._

- **Inicio de sesión de cajeros con `sucursalId` y sincronización offline de bitácora** — Pertenece a la aplicación de escritorio POS y se implementará en su propia feature.
- **Propagación de sucursal activa en `obtener_contexto`** — No aplica al login de administrador (acceso global); se resolverá al implementar la sesión por sucursal.
- **Cierre de sesión (logout) y renovación de sesión (refresh)** — Se implementarán como features/endpoints separados.
- **Recuperación, restablecimiento o cambio de contraseña** — Fuera de este alcance (pendiente en backlog de seguridad).
- **Registro o alta de nuevos usuarios y gestión de roles/permisos** — Pertenece a las features de administración de usuarios.
- **Autenticación de dos factores (2FA) o inicio de sesión con proveedores externos (OAuth/SSO)** — No requerido en esta fase.
- **Interfaz gráfica (pantalla de login)** — Este alcance cubre únicamente la lógica de negocio y la API del backend.