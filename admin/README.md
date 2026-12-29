# Duper Control — consola privada de administración

Aplicación web independiente del cliente Android. No ofrece registro, invitaciones ni creación de administradores desde el navegador.

## Incluye

- Inicio de sesión de Supabase Auth y lista de propietarios permitidos (`duper_admin_owners`).
- Segundo factor TOTP obligatorio: si el propietario aún no tiene uno, el panel guía el alta y la verificación.
- Resumen actualizado cada 15 segundos: cuentas, servidores, miembros, mensajes, sesiones recientes, reportes, tamaño SQL, Storage y conexiones.
- Gestión de perfiles, correo de Auth, recuperación de contraseña, bloqueo global y revocación de sesiones Duper.
- Gestión de servidores, roles, canales, miembros, bloqueos y asignación de roles.
- Bandeja de reportes procedentes de `POST /safety/report` (`st_reports`) con ciclo de revisión privado.
- Inventario de archivos con enlaces temporales de vista previa y eliminación limitada a adjuntos huérfanos.
- Auditoría de cambios administrativos.

## Requisitos de backend (una sola vez)

1. Usa una cuenta de Supabase Auth existente para cada Dueño. No existe alta pública en esta web.
2. Abre el SQL Editor del proyecto Duper y ejecuta el archivo `../supabase/admin/setup.sql` completo.
3. En el mismo SQL Editor, sustituye `OWNER_EMAIL_HERE` en la consulta de bootstrap que aparece al final del archivo y ejecuta esa consulta por separado. Comprueba que inserta exactamente el usuario correcto en `duper_admin_owners`. Repite el paso únicamente para otros propietarios autorizados.
4. Despliega la Edge Function `admin`:

   ```bash
   supabase functions deploy admin
   ```

5. Configura el secreto `DUPER_ADMIN_ALLOWED_ORIGIN` con el origen exacto del sitio ya publicado, por ejemplo `https://admin.tu-dominio.com` (sin barra final). La función comprueba ese origen en CORS. Conserva `SUPABASE_URL`, `SUPABASE_ANON_KEY` y `SUPABASE_SERVICE_ROLE_KEY` en los secretos del runtime de Edge Functions. **Nunca** copies el service-role/secret key a Vite, al HTML, al repositorio ni al navegador.
6. Para mostrar el disco asignado, usado y disponible del proyecto, crea un token fine-grained de Supabase Management API de solo lectura con los permisos `infra_disk_config_read` y `logs_read` y configúralo como secreto `SUPABASE_MANAGEMENT_API_TOKEN` de la Edge Function. El panel lo consulta desde el servidor; nunca lo envíes al navegador. Si no se configura, el panel seguirá mostrando las métricas SQL locales e indicará que la medición de plataforma no está conectada.
7. Comprueba que el SMTP/plantilla de recuperación de Auth están configurados si deseas enviar correos de restablecimiento de contraseña.

Las tablas de administración se mantienen sin grants para `anon` y `authenticated`; solamente la Edge Function de confianza las consulta mediante la clave del servidor. La tabla de propietarios no tiene políticas de lectura pública.

## Desarrollo

```bash
cp .env.example .env.local
# Completa únicamente URL del proyecto y clave publicable/anon.
npm install
npm run dev
```

Para compilar:

```bash
npm run build
npm run preview
```

Variables públicas necesarias:

- `VITE_SUPABASE_URL`
- `VITE_SUPABASE_ANON_KEY` (o clave publicable `sb_publishable_...` compatible)

No agregues variables `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_SECRET_KEY`, tokens personales de Supabase ni contraseñas privadas al prefijo `VITE_`.

## Métricas y precisión

El panel mide el tamaño actual de la base PostgreSQL, conexiones cliente observadas, una estimación de filas por tabla, bytes y objetos de `duper-files`, y latencia de la llamada SQL que recoge esas métricas. El RTT del navegador es el tiempo de ida y vuelta hasta la Edge Function, no un ping ICMP.

El tamaño del disco que Supabase presenta en sus informes puede actualizarse diariamente; no se debe interpretar como una lectura por segundo. Los topes facturables del plan, créditos y cuotas de toda la organización no se deducen de las tablas SQL. El token de Management API habilita el tamaño del disco asignado y su disponibilidad en este panel, además de las series del Metrics API de Postgres/infraestructura. El panel mantiene una caché de 60 segundos y consulta como máximo cada minuto esa API; las cuotas de facturación/uso por organización requieren además permisos de lectura de Billing/Usage. El panel no inventa una cuota cuando ese acceso no está configurado.

## Contraseñas y cuentas vinculadas

Supabase Auth no ofrece una operación para revelar la contraseña actual. El panel muestra correo, proveedores e identidades y permite actualizar el correo desde el backend de confianza o enviar el flujo de recuperación. No almacena, registra ni presenta contraseñas. No se emiten contraseñas temporales que el cliente Duper no esté preparado para obligar a cambiar en el siguiente inicio de sesión.

## Límites actuales de la consola

- Los archivos de perfil (avatar, iconos, banners y fondos) se muestran, pero no se borran desde la consola para evitar romper referencias. La eliminación de adjuntos está restringida a objetos que superan la comprobación de referencias a mensajes.
- El estado de los reportes se guarda separado de `st_reports`, para no modificar el contrato que usa la APK.
- Algunas estadísticas de filas son estimaciones de Postgres, no conteos exactos.
- La consola no administra la facturación ni cambia el plan de Supabase.
