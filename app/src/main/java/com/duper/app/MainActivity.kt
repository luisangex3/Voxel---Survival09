package com.duper.app

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import org.json.JSONArray
import org.json.JSONObject
import java.security.SecureRandom
import java.util.concurrent.Executors

class MainActivity : Activity() {
    private val io = Executors.newSingleThreadExecutor()
    private val ui = Handler(Looper.getMainLooper())
    private val prefs by lazy { getSharedPreferences("duper", MODE_PRIVATE) }
    private val channels = listOf("general", "juegos", "memes")
    private var channel = "general"
    private var poll: Runnable? = null

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        Supabase.refresh = prefs.getString("refresh", "").orEmpty()
        if (intent.data != null) {
            googleReturn(intent)
        } else if (Supabase.refresh.isBlank()) {
            showLogin()
        } else {
            task({ Supabase.renew() }, { clearSession(); showLogin() }) { enter() }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        googleReturn(intent)
    }

    private fun google() {
        val bytes = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val verifier = bytes.joinToString("") { "%02x".format(it) }
        prefs.edit().putString("verifier", verifier).apply()
        try {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(Supabase.googleUrl(verifier))))
        } catch (_: Exception) {
            toast("No se pudo abrir el navegador")
        }
    }

    private fun googleReturn(intent: Intent) {
        val uri = intent.data ?: return
        intent.data = null
        val error = uri.getQueryParameter("error_description")
        if (!error.isNullOrBlank()) {
            toast("Google no pudo completar el acceso")
            showLogin()
            return
        }
        val code = uri.getQueryParameter("code")
        val verifier = prefs.getString("verifier", "").orEmpty()
        if (code.isNullOrBlank() || verifier.isBlank()) {
            toast("No se pudo completar el acceso con Google")
            showLogin()
        } else {
            task({ Supabase.exchange(code, verifier) }, { showLogin() }) {
                prefs.edit().remove("verifier").apply()
                enter()
            }
        }
    }

    private fun <T> task(work: () -> T, fail: (() -> Unit)? = null, done: (T) -> Unit) {
        io.execute {
            try {
                val result = work()
                ui.post {
                    if (!isFinishing && !isDestroyed) done(result)
                }
            } catch (error: Exception) {
                ui.post {
                    if (!isFinishing && !isDestroyed) {
                        toast(Supabase.friendlyError(error))
                        fail?.invoke()
                    }
                }
            }
        }
    }

    private fun toast(message: String) = Toast.makeText(this, message, Toast.LENGTH_LONG).show()

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun column(): LinearLayout = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        setPadding(dp(20), dp(20), dp(20), dp(20))
        layoutParams = ViewGroup.LayoutParams(-1, -1)
    }

    private fun field(hintText: String, type: Int = InputType.TYPE_CLASS_TEXT) = EditText(this).apply {
        hint = hintText
        inputType = type
        setSingleLine(true)
    }

    private fun button(textValue: String, click: () -> Unit) = Button(this).apply {
        text = textValue
        isAllCaps = false
        setOnClickListener { click() }
    }

    private fun showLogin() {
        poll?.let(ui::removeCallbacks)
        poll = null

        val root = column()
        val title = TextView(this).apply {
            text = "Duper"
            textSize = 32f
            setPadding(0, 0, 0, dp(12))
        }
        val name = field("Nombre de usuario (para crear cuenta)")
        val mail = field(
            "Correo",
            InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
        )
        val pass = field(
            "Contraseña",
            InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        )
        root.addView(title)
        root.addView(name)
        root.addView(mail)
        root.addView(pass)
        root.addView(button("Entrar") {
            val email = mail.text.toString().trim()
            val password = pass.text.toString()
            if (email.isBlank() || password.isBlank()) {
                toast("Escribe tu correo y contraseña")
            } else {
                task({ Supabase.login(email, password) }) { enter() }
            }
        })
        root.addView(button("Crear cuenta") {
            val username = name.text.toString().trim()
            val email = mail.text.toString().trim()
            val password = pass.text.toString()
            when {
                username.length < 3 -> toast("El nombre necesita al menos 3 caracteres")
                email.isBlank() || password.isBlank() -> toast("Escribe tu correo y contraseña")
                else -> task({ Supabase.signup(email, password, username) }) { enter() }
            }
        })
        root.addView(button("Continuar con Google") { google() })
        setContentView(root)
    }

    private fun enter() {
        if (Supabase.token.isBlank()) {
            showLogin()
            return
        }
        prefs.edit().putString("refresh", Supabase.refresh).apply()
        poll?.let(ui::removeCallbacks)

        val root = column()
        val tabs = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val messages = TextView(this).apply {
            textSize = 16f
            setTextIsSelectable(true)
            setPadding(dp(4), dp(8), dp(4), dp(8))
        }
        val scroll = ScrollView(this).apply { addView(messages) }
        val input = field("Escribe un mensaje", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE).apply {
            setSingleLine(false)
            minLines = 2
            maxLines = 4
        }

        fun loadMessages() {
            val requestedChannel = channel
            task({
                Supabase.api(
                    "duper_messages?select=content,duper_users(username)" +
                        "&channel=eq." + requestedChannel + "&order=id.desc&limit=50"
                )
            }) { response ->
                prefs.edit().putString("refresh", Supabase.refresh).apply()
                if (requestedChannel != channel) return@task
                val array = JSONArray(response)
                val lines = (array.length() - 1 downTo 0).map { index ->
                    val message = array.getJSONObject(index)
                    readUsername(message) + ": " + message.optString("content")
                }
                val display = if (lines.isEmpty()) "Todavía no hay mensajes en este canal." else lines.joinToString("\n\n")
                if (display != messages.text.toString()) {
                    messages.text = display
                    scroll.post { scroll.fullScroll(ScrollView.FOCUS_DOWN) }
                }
            }
        }

        channels.forEach { name ->
            tabs.addView(
                button("#" + name) {
                    channel = name
                    messages.text = "Cargando…"
                    loadMessages()
                },
                LinearLayout.LayoutParams(0, -2, 1f)
            )
        }
        root.addView(tabs)
        root.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f))
        root.addView(input)
        var sending = false
        val sendButton = button("Enviar") {
            val content = input.text.toString().trim()
            val selectedChannel = channel
            when {
                sending -> Unit
                content.isBlank() -> toast("Escribe un mensaje primero")
                else -> {
                    sending = true
                    task({
                        Supabase.api(
                            "duper_messages",
                            JSONObject().put("channel", selectedChannel).put("content", content).toString()
                        )
                    }, {
                        sending = false
                    }) {
                        sending = false
                        input.setText("")
                        loadMessages()
                    }
                }
            }
        }
        root.addView(sendButton)
        root.addView(button("Cerrar sesión") {
            clearSession()
            showLogin()
        })
        setContentView(root)

        // Mantiene el chat actualizado mientras la pantalla está abierta.
        loadMessages()
        poll = object : Runnable {
            override fun run() {
                if (!isFinishing && !isDestroyed) {
                    loadMessages()
                    ui.postDelayed(this, 5000)
                }
            }
        }.also { ui.postDelayed(it, 5000) }
    }

    private fun readUsername(message: JSONObject): String {
        return when (val relation = message.opt("duper_users")) {
            is JSONObject -> relation.optString("username", "Usuario")
            is JSONArray -> relation.optJSONObject(0)?.optString("username", "Usuario") ?: "Usuario"
            else -> "Usuario"
        }
    }

    private fun clearSession() {
        prefs.edit().remove("refresh").remove("verifier").apply()
        Supabase.clearSession()
        poll?.let(ui::removeCallbacks)
        poll = null
    }

    override fun onDestroy() {
        poll?.let(ui::removeCallbacks)
        io.shutdown()
        super.onDestroy()
    }
}
