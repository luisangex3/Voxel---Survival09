from pathlib import Path

app = Path("admin/src/App.tsx")
source = app.read_text(encoding="utf-8")
if "export default App" not in source:
    app.write_text(source.rstrip() + "\n\nexport default App;\n", encoding="utf-8")

edge = Path("supabase/functions/admin/index.ts")
source = edge.read_text(encoding="utf-8")
old = """  const { data: assurance, error: assuranceError } = await userClient.auth.mfa.getAuthenticatorAssuranceLevel(token)
  const currentLevel = assurance?.currentLevel ?? 'aal1'
  if (action !== 'status' && (assuranceError || currentLevel !== 'aal2')) {
    throw new AdminError('MFA_REQUIRED', 403)
  }
  return { actor: userData.user, currentLevel, nextLevel: assurance?.nextLevel ?? 'aal1' }
"""
new = """  // getUser(token) above validates the JWT signature with Supabase Auth.
  // Read the signed AAL claim from that already-validated token; older supabase-js
  // versions do not accept a JWT argument in getAuthenticatorAssuranceLevel().
  let claims: Record<string, unknown> = {}
  try {
    const payload = token.split('.')[1]
    if (payload) {
      const normalized = payload.replace(/-/g, '+').replace(/_/g, '/')
      claims = JSON.parse(atob(normalized.padEnd(Math.ceil(normalized.length / 4) * 4, '=')))
    }
  } catch {
    claims = {}
  }
  const currentLevel = claims.aal === 'aal2' ? 'aal2' : 'aal1'
  if (action !== 'status' && currentLevel !== 'aal2') {
    throw new AdminError('MFA_REQUIRED', 403)
  }
  return { actor: userData.user, currentLevel, nextLevel: currentLevel === 'aal1' ? 'aal2' : 'aal2' }
"""
if old in source:
    source = source.replace(old, new)
elif "getAuthenticatorAssuranceLevel(token)" in source:
    raise SystemExit("Unexpected MFA authorization source; refusing blind patch.")
source = source.replace("u.banned_until", "(u as any).banned_until")
source = source.replace("authUser.banned_until", "(authUser as any).banned_until")
source = source.replace("authBefore.data.user.banned_until", "(authBefore.data.user as any).banned_until")
source = source.replace("authUser?.banned_until", "(authUser as any)?.banned_until")
edge.write_text(source, encoding="utf-8")
print("Admin source restored and compatibility fixes applied.")
