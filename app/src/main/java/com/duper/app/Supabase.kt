package com.duper.app

import android.util.Base64
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

class HttpError(val code: Int, val responseBody: String) : Exception("HTTP " + code)

object Supabase {
    @Volatile var token = ""
    @Volatile var refresh = ""

    fun clearSession() {
        token = ""
        refresh = ""
    }

    private fun send(path: String, body: String? = null): String {
        val connection = (URL(SUPABASE_URL.trimEnd('/') + path).openConnection() as HttpURLConnection).apply {
            requestMethod = if (body == null) "GET" else "POST"
            connectTimeout = 15000
            readTimeout = 15000
            useCaches = false
            setRequestProperty("apikey", SUPABASE_KEY)
            setRequestProperty("Accept", "application/json")
            if (token.isNotBlank()) setRequestProperty("Authorization", "Bearer " + token)
            if (body != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
            }
        }

        try {
            if (body != null) {
                connection.outputStream.use { output ->
                    output.write(body.toByteArray(Charsets.UTF_8))
                }
            }
            val status = connection.responseCode
            val response = (if (status in 200..299) connection.inputStream else connection.errorStream)
                ?.bufferedReader(Charsets.UTF_8)
                ?.use { it.readText() }
                .orEmpty()
            if (status !in 200..299) throw HttpError(status, response)
            return response
        } finally {
            connection.disconnect()
        }
    }

    private fun session(path: String, payload: JSONObject) {
        // Evita reutilizar por accidente una sesión anterior durante un nuevo inicio de sesión.
        clearSession()
        val response = JSONObject(send(path, payload.toString()))
        token = response.optString("access_token")
        refresh = response.optString("refresh_token")
        if (token.isBlank()) {
            throw Exception("Cuenta creada. Revisa tu correo para confirmarla y después inicia sesión.")
        }
    }

    fun login(email: String, password: String) = session(
        "/auth/v1/token?grant_type=password",
        JSONObject().put("email", email).put("password", password)
    )

    fun signup(email: String, password: String, username: String) = session(
        "/auth/v1/signup",
        JSONObject().put("email", email).put("password", password)
            .put("data", JSONObject().put("username", username))
    )

    fun googleUrl(verifier: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray(Charsets.UTF_8))
        val challenge = Base64.encodeToString(
            digest,
            Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING
        )
        return SUPABASE_URL + "/auth/v1/authorize?provider=google" +
            "&redirect_to=duper://login" +
            "&code_challenge=" + challenge + "&code_challenge_method=s256"
    }

    fun exchange(code: String, verifier: String) = session(
        "/auth/v1/token?grant_type=pkce",
        JSONObject().put("auth_code", code).put("code_verifier", verifier)
    )

    fun renew() = session(
        "/auth/v1/token?grant_type=refresh_token",
        JSONObject().put("refresh_token", refresh)
    )

    // Renueva una sola vez si Supabase rechaza el access token por expiración.
    fun api(path: String, body: String? = null): String = try {
        send("/rest/v1/" + path, body)
    } catch (error: HttpError) {
        if (error.code != 401 || refresh.isBlank()) throw error
        renew()
        send("/rest/v1/" + path, body)
    }

    fun friendlyError(error: Exception): String {
        if (error !is HttpError) {
            return error.message?.takeIf { it.isNotBlank() } ?: "Ocurrió un error inesperado"
        }
        return when (error.code) {
            400, 401 -> "Datos incorrectos o sesión no válida. Revisa tus datos e inténtalo otra vez."
            403 -> "No tienes permiso para realizar esta acción. Revisa las políticas de Supabase."
            404 -> "No se encontró el recurso solicitado en Supabase."
            409 -> "Ese registro ya existe."
            429 -> "Demasiados intentos. Espera un momento y vuelve a probar."
            in 500..599 -> "El servidor de Supabase tuvo un problema. Inténtalo más tarde."
            else -> "No se pudo completar la solicitud (HTTP " + error.code + ")."
        }
    }
}
