# NextLevel

Aplicación Android nativa de recargas y productos digitales, con backend propio para conectar la API de Next Level.

## Proyecto

- **Android:** Kotlin, Jetpack Compose y Android SDK 36.
- **Backend:** Node.js + PostgreSQL.
- **Catálogo:** juegos, recargas y Gift Cards disponibles en la tienda.
- **Precios:** calculados y validados exclusivamente en el backend; la app muestra el importe final al cliente.
- **Cuenta:** registro, inicio de sesión, perfil, historial de pagos/recargas y referencias. La integración con Firebase está preparada documentalmente, pero pendiente de configurar.
- **Soporte y recepción de saldo Cubacel:** +53 51110279.

## Estructura del repositorio

```text
NextLevel/
├── android/     Aplicación Android Studio
└── backend/     API privada Node.js y esquema PostgreSQL
```

## Compilar el APK

Requisitos: JDK 17, Android SDK 36 y conexión a Internet.

Desde la raíz del repositorio:

```bash
cd NextLevel/android
./gradlew --no-daemon :app:assembleDebug
```

El APK se genera en:

`NextLevel/android/app/build/outputs/apk/debug/app-debug.apk`

También se compila automáticamente con GitHub Actions: [NextLevel Android APK](https://github.com/luisangex3/Voxel---Survival09/actions/workflows/nextlevel-build.yml). En una ejecución exitosa, descarga el artefacto `NextLevel-debug-apk` y extrae `app-debug.apk`.

La compilación verificada del 21 de diciembre de 2026 produjo un APK Debug instalable de 19 MB. Es una compilación de pruebas, no una versión Release firmada para distribución pública.

## Firebase

Consulta [NextLevel/FIREBASE_SETUP.md](NextLevel/FIREBASE_SETUP.md) para registrar el paquete Android `com.nextlevel.app`, añadir `google-services.json` y planificar Authentication, Firestore, FCM y Crashlytics. Firebase todavía no se ha conectado a la compilación actual; el inicio de sesión continúa usando la API propia.

## Configurar el backend

```bash
cd NextLevel/backend
cp .env.example .env
npm install
npm test
npm start
```

Completa las variables de entorno de `.env.example` en el servidor. La API Key privada de Next Level debe permanecer únicamente en el backend, nunca dentro de la APK ni en GitHub.

Configura `API_BASE_URL` en `NextLevel/android/app/build.gradle.kts` con la URL HTTPS pública de tu backend antes de operar la tienda.

## Pagos con saldo Cubacel

La aplicación utiliza saldo móvil como método de pago. Las solicitudes quedan en estado `PENDING_REVIEW` hasta que el administrador verifica la transferencia. Solo después de aprobarla el backend envía la orden al proveedor y consume el saldo Nxc de la cuenta revendedora.

No se ha configurado verificación automática de ETECSA: para automatizarla haría falta una API o integración autorizada que confirme los movimientos. Tampoco se debe inventar la conversión entre Nxc/USD y CUP; define `NXC_TO_CUP_RATE` con la tasa real que aplicará la tienda. Hasta entonces no se deben aceptar cobros calculados con una tasa supuesta.

El mismo número se usa para recibir saldo y soporte por WhatsApp: **+53 51110279**.
