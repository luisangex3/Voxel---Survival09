package com.nextlevel.app

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

private const val PREFS = "nextlevel_secure"

class SessionStore(context: Context) {
    private val masterKey = MasterKey.Builder(context)
        .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
        .build()
    private val prefs = EncryptedSharedPreferences.create(
        context, PREFS, masterKey,
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
    )
    fun token(): String? = prefs.getString("token", null)
    fun saveToken(token: String) { prefs.edit().putString("token", token).apply() }
    fun clear() { prefs.edit().clear().apply() }
}

data class GameProduct(
    val productId: String,
    val name: String,
    val type: String,
    val gameId: String,
    val gameName: String,
    val region: String,
    val sellPrice: Double,
    val currency: String,
    val available: Boolean,
    val requiresPlayerId: Boolean,
    val requiresZoneId: Boolean,
    val faceValue: String?
)

data class PlayerValidation(val status: String, val nickname: String?, val message: String)

data class PaymentItem(
    val id: String,
    val productId: String,
    val productName: String,
    val productType: String,
    val gameName: String,
    val playerId: String,
    val zoneId: String,
    val transferReference: String,
    val salePrice: Double,
    val currency: String,
    val paymentStatus: String,
    val deliveryStatus: String,
    val createdAt: String,
    val giftCardCodes: List<String>
)

data class PaymentConfig(
    val receiverNumber: String,
    val label: String,
    val automaticVerification: Boolean,
    val supportWhatsApp: String
)

data class ReferralInfo(val code: String, val total: Int, val active: Int, val link: String)

object ApiClient {
    private val baseUrl: String get() = BuildConfig.API_BASE_URL.trimEnd('/')

    suspend fun getProducts(): List<GameProduct> = withContext(Dispatchers.IO) {
        val json = request("GET", "/api/products")
        val array = json.optJSONArray("products") ?: return@withContext emptyList()
        buildList {
            for (i in 0 until array.length()) {
                val p = array.getJSONObject(i)
                val game = p.optJSONObject("game")
                val capabilities = p.optJSONObject("capabilities")
                val type = p.optString("type", "TOPUP")
                add(GameProduct(
                    productId = p.getString("productId"),
                    name = p.optString("name", "Producto"),
                    type = type,
                    gameId = game?.optString("id", "other") ?: "other",
                    gameName = game?.optString("name", "Otros servicios") ?: "Otros servicios",
                    region = p.optString("region", ""),
                    sellPrice = p.optDouble("sellPrice", 0.0),
                    currency = p.optString("currency", "USD"),
                    available = p.optBoolean("available", false),
                    requiresPlayerId = capabilities?.optBoolean("requiresPlayerId", type != "GIFT_CARD") ?: (type != "GIFT_CARD"),
                    requiresZoneId = capabilities?.optBoolean("requiresZoneId", false) ?: false,
                    faceValue = p.optJSONObject("faceValue")?.optString("amount") ?: p.optString("faceValue", "").takeIf { it.isNotBlank() && it != "null" }
                ))
            }
        }
    }

    suspend fun getPaymentConfig(): PaymentConfig = withContext(Dispatchers.IO) {
        val payment = request("GET", "/api/config").optJSONObject("payment") ?: JSONObject()
        PaymentConfig(
            receiverNumber = payment.optString("receiverNumber", ""),
            label = payment.optString("label", "Saldo móvil Cubacel"),
            automaticVerification = payment.optBoolean("automaticVerification", false),
            supportWhatsApp = payment.optString("supportWhatsApp", BuildConfig.WHATSAPP_NUMBER)
        )
    }

    suspend fun validatePlayer(token: String, productId: String, playerId: String, zoneId: String? = null): PlayerValidation = withContext(Dispatchers.IO) {
        val body = JSONObject().put("productId", productId).put("playerId", playerId)
        if (!zoneId.isNullOrBlank()) body.put("zoneId", zoneId)
        val result = request("POST", "/api/player/validate", body, token)
        val verification = result.optJSONObject("verification")
        PlayerValidation(
            status = verification?.optString("status") ?: "UNAVAILABLE",
            nickname = result.optJSONObject("player")?.optString("nickname"),
            message = verification?.optString("message") ?: "No se pudo verificar ahora. Revisa el ID."
        )
    }

    suspend fun createPaymentRequest(
        token: String,
        productId: String,
        playerId: String?,
        zoneId: String?,
        transferReference: String,
        payerPhone: String?,
        acceptUnverified: Boolean = false
    ): JSONObject = withContext(Dispatchers.IO) {
        val body = JSONObject()
            .put("productId", productId)
            .put("transferReference", transferReference)
            .put("acceptUnverified", acceptUnverified)
        if (!playerId.isNullOrBlank()) body.put("playerId", playerId)
        if (!zoneId.isNullOrBlank()) body.put("zoneId", zoneId)
        if (!payerPhone.isNullOrBlank()) body.put("payerPhone", payerPhone)
        request("POST", "/api/payments", body, token)
    }

    suspend fun getPayments(token: String): List<PaymentItem> = withContext(Dispatchers.IO) {
        val json = request("GET", "/api/payments", token = token)
        val array = json.optJSONArray("payments") ?: return@withContext emptyList()
        buildList {
            for (i in 0 until array.length()) {
                val p = array.getJSONObject(i)
                add(PaymentItem(
                    id = p.optString("id"),
                    productId = p.optString("productId", ""),
                    productName = p.optString("productName", "Producto"),
                    productType = p.optString("productType", "TOPUP"),
                    gameName = p.optString("gameName", ""),
                    playerId = p.optString("playerId", ""),
                    zoneId = p.optString("zoneId", ""),
                    transferReference = p.optString("transferReference", ""),
                    salePrice = p.optDouble("salePrice", 0.0),
                    currency = p.optString("currency", "USD"),
                    paymentStatus = p.optString("paymentStatus", "PENDING_REVIEW"),
                    deliveryStatus = p.optString("deliveryStatus", "PENDING"),
                    createdAt = p.optString("createdAt", ""),
                    giftCardCodes = buildList {
                        val codes = p.optJSONArray("giftCardCodes")
                        if (codes != null) for (j in 0 until codes.length()) {
                            val code = codes.optJSONObject(j)?.optString("code") ?: codes.optString(j)
                            if (code.isNotBlank() && code != "null") add(code)
                        }
                    }
                ))
            }
        }
    }

    suspend fun login(email: String, password: String): JSONObject = withContext(Dispatchers.IO) {
        request("POST", "/api/auth/login", JSONObject().put("email", email).put("password", password))
    }

    suspend fun register(email: String, password: String, referralCode: String?): JSONObject = withContext(Dispatchers.IO) {
        val body = JSONObject().put("email", email).put("password", password)
        if (!referralCode.isNullOrBlank()) body.put("referralCode", referralCode)
        request("POST", "/api/auth/register", body)
    }

    suspend fun getReferrals(token: String): ReferralInfo = withContext(Dispatchers.IO) {
        val json = request("GET", "/api/referrals/me", token = token)
        ReferralInfo(json.optString("code"), json.optInt("total"), json.optInt("active"), json.optString("link"))
    }

    private fun request(method: String, path: String, body: JSONObject? = null, token: String? = null): JSONObject {
        if (baseUrl.contains("TU-DOMINIO")) error("La tienda todavía no está disponible. Contacta con soporte.")
        val connection = (URL(baseUrl + path).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = 12_000
            readTimeout = 18_000
            setRequestProperty("Accept", "application/json")
            if (body != null) setRequestProperty("Content-Type", "application/json; charset=utf-8")
            if (!token.isNullOrBlank()) setRequestProperty("Authorization", "Bearer $token")
            if (body != null) {
                doOutput = true
                outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
            }
        }
        val code = connection.responseCode
        val stream = if (code in 200..299) connection.inputStream else connection.errorStream
        val text = stream?.bufferedReader()?.use { it.readText() }.orEmpty()
        connection.disconnect()
        val result = if (text.isBlank()) JSONObject() else JSONObject(text)
        if (code !in 200..299) {
            val error = result.optJSONObject("error")
            throw IllegalStateException(error?.optString("message") ?: "Error de servidor ($code)")
        }
        return result
    }
}
