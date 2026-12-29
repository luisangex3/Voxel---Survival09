# Preparación de Duper Control

La consola administrativa web vive en `admin/` y usa una Edge Function dedicada en `supabase/functions/admin/`. No forma parte de la APK ni debe incluir credenciales de servicio en el frontend.

Sigue `admin/README.md` para instalar las tablas privadas, añadir manualmente el primer Dueño a la lista permitida, desplegar la función y configurar el origen CORS.

La consola exige MFA TOTP y registra los cambios en `duper_admin_audit`. No incluye registro público y no puede consultar contraseñas existentes.
