# Duper Android release setup

CI always builds a **debug-only APK for internal testing**. Until production settings are supplied, it also builds an **unsigned optimized ARM release diagnostic**. Neither artifact is a public release or suitable for MediaFire.

The workflow publishes ARM APKs and a signed Play Store AAB only when all of the following are configured:

1. The Android `applicationId` is a Duper-owned package ID, not the inherited `chat.revolt`. A suggested new ID is `com.duper.chat`. Duper then installs as its own app instead of trying to replace Stoat.
2. Firebase Console has a separate Android app registered with that exact package ID. Put its downloaded `google-services.json` in the repository root; the build copies it into `for-android/app/google-services.json`. Do not reuse a copied Stoat/debug client.
3. The repository variable `DUPER_GOOGLE_WEB_CLIENT_ID` contains the OAuth Web client ID used by Google Sign-In.
4. The repository has these **Actions secrets**:
   - `DUPER_RELEASE_KEYSTORE_BASE64`: base64 of a private upload keystore created and kept offline.
   - `DUPER_RELEASE_STORE_PASSWORD`
   - `DUPER_RELEASE_KEY_ALIAS`
   - `DUPER_RELEASE_KEY_PASSWORD`

Create the upload key locally, back it up securely, and add only its base64-encoded contents and passwords to GitHub Actions Secrets. Never commit the `.jks`/`.keystore` file, its password, or a private key to this public repository. The same signing key is required for every future update of the same package.

Until these requirements are met, CI deliberately skips production ARM APK/AAB artifacts. It still builds a universal debug APK for internal testing and an **unsigned, optimized ARM release diagnostic** to measure R8/resource shrinking. The unsigned diagnostic APKs are not installable or distributable releases and must never be uploaded to MediaFire. Both diagnostic builds continue to use the inherited package ID until the Duper application ID is registered and configured.
