#!/usr/bin/env python3
"""Use Supabase Auth confirmation and CAPTCHA instead of admin auto-confirm."""
from pathlib import Path

ROOT = Path("for-android")


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text(encoding="utf-8")
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one match, found {count}.")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")


# Supabase public signUp honors project email confirmation and the CAPTCHA
# token provided by the Android registration screen.
api = Path("supabase/functions/api/index.ts")
old_signup = """    if (route === 'POST /auth/account/create') {
      const b = await bodyJson(req)
      if (!b.email || String(b.password ?? '').length < 8) return err('ShortPassword')
      const { error } = await db.auth.admin.createUser({ email: String(b.email).trim().toLowerCase(), password: String(b.password), email_confirm: true })
      if (error) return err(error.message.toLowerCase().includes('already') ? 'EmailAlreadyRegistered' : 'FailedValidation', 400)
      return empty()
    }
"""
new_signup = """    if (route === 'POST /auth/account/create') {
      const b = await bodyJson(req)
      const email = String(b.email ?? '').trim().toLowerCase()
      const password = String(b.password ?? '')
      const captchaToken = typeof b.captcha === 'string' ? b.captcha.trim() : ''
      if (!email.includes('@')) return err('InvalidEmail')
      if (password.length < 8) return err('ShortPassword')

      const client = createClient(URL_, ANON, { auth: { persistSession: false, autoRefreshToken: false } })
      const { error } = await client.auth.signUp({
        email,
        password,
        options: captchaToken ? { captchaToken } : {},
      })
      if (error) {
        const message = String(error.message ?? '').toLowerCase()
        if (message.includes('already') || message.includes('registered')) {
          return err('EmailAlreadyRegistered', 400)
        }
        if (message.includes('captcha')) return err('CaptchaFailed', 400)
        console.warn('Duper account registration failed', { name: error.name, message: error.message })
        return err('FailedValidation', 400)
      }
      return empty()
    }
"""
replace_once(api, old_signup, new_signup, "Supabase email registration")

# Verify the current password, then update the signed-in user's email. With
# Confirm email enabled, Supabase sends its real email-change confirmation.
old_email = """      const { error } = await db.auth.admin.updateUserById(authId, { email, email_confirm: true })
      return error ? err('EmailAlreadyRegistered', 409) : empty()
"""
new_email = """      const { error } = await client.auth.updateUser({ email })
      if (error) {
        const message = String(error.message ?? '').toLowerCase()
        if (message.includes('already') || message.includes('registered')) {
          return err('EmailAlreadyRegistered', 409)
        }
        console.warn('Duper email change request failed', { name: error.name, message: error.message })
        return err('FailedValidation', 400)
      }
      return empty()
"""
replace_once(api, old_email, new_email, "Supabase email-change confirmation")

screen = ROOT / "shared/src/commonMain/kotlin/chat/stoat/screens/register/RegisterVerifyScreen.kt"
source = screen.read_text(encoding="utf-8")

def add_import(line: str, anchor: str) -> None:
    global source
    if line in source:
        return
    if source.count(anchor) != 1:
        raise SystemExit(f"Could not insert {line.strip()}: import anchor not unique.")
    source = source.replace(anchor, anchor + line, 1)

add_import(
    "import androidx.compose.material3.TextButton\n",
    "import androidx.compose.material3.Text\n",
)
add_import(
    "import chat.stoat.navigation.Route\n",
    "import chat.stoat.navigation.Navigator\n",
)

old_action = """            Button(onClick = openEmailApp) {
                Text(text = stringResource(Res.string.open_mail_app))
            }
"""
new_action = """            Button(onClick = openEmailApp) {
                Text(text = stringResource(Res.string.open_mail_app))
            }

            Spacer(modifier = Modifier.height(12.dp))

            TextButton(onClick = {
                navigator.resetTo(Route.Login.Greeting)
            }) {
                Text("Volver a iniciar sesión")
            }
"""
if new_action not in source:
    if source.count(old_action) != 1:
        raise SystemExit("Could not locate the register email confirmation actions.")
    source = source.replace(old_action, new_action, 1)

screen.write_text(source, encoding="utf-8")
print("Duper registration/email changes now use Supabase confirmation; the verification screen can return to login.")
