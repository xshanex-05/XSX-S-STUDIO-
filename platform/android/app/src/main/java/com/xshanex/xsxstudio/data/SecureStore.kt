package com.xshanex.xsxstudio.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import com.xshanex.xsxstudio.net.ServerUrl
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Pairing token encrypted at rest with an AES-256-GCM key that never
 * leaves the Android Keystore. Only ciphertext + IV go into
 * SharedPreferences; backup / device-transfer extraction is disabled
 * in the manifest (allowBackup=false + backup rules), so neither the
 * token nor the key can leave the phone through a backup.
 *
 * Lifecycle:
 *  - expiry: the server's expires_at (epoch seconds) is stored at
 *    pairing; an expired token reads as unpaired and is wiped.
 *    A pasted token has unknown expiry (0) and relies on the
 *    server answering 401, which the UI surfaces as re-pair.
 *  - revocation: Disconnect calls POST /v1/auth/revoke first, then
 *    clear() deletes the Keystore key itself, so the stored
 *    ciphertext is unrecoverable even if prefs were copied.
 *  - cleartext opt-in: stored per exact origin, only ever set
 *    after the warning dialog; cleared on disconnect.
 */
class SecureStore(context: Context) {
    private val prefs = context.getSharedPreferences("xsx_secure", Context.MODE_PRIVATE)

    fun serverUrl(): String? = prefs.getString(KEY_SERVER, null)?.takeIf { it.isNotBlank() }
    fun workstationName(): String? = prefs.getString(KEY_WS, null)

    /** Stable client_id for pairing/version vector. Server requires
     *  ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$; generated once, kept
     *  across disconnects (not a secret). */
    fun clientId(): String {
        prefs.getString(KEY_CLIENT, null)?.takeIf { it.isNotBlank() }
            ?.let { return it }
        val id = "android-" + java.util.UUID.randomUUID()
            .toString().replace("-", "").take(12)
        prefs.edit().putString(KEY_CLIENT, id).apply()
        return id
    }

    /** Epoch seconds; 0 = unknown (pasted token). */
    fun expiresAt(): Long = prefs.getLong(KEY_EXPIRES, 0L)

    fun isExpired(nowSeconds: Long = System.currentTimeMillis() / 1000): Boolean {
        val exp = expiresAt()
        return exp > 0 && exp <= nowSeconds
    }

    fun isPaired(): Boolean = serverUrl() != null && token() != null

    /** True only when the user explicitly opted this exact origin
     *  into cleartext after the warning. HTTPS needs no opt-in. */
    fun isCleartextOptedIn(url: String): Boolean =
        prefs.getString(KEY_CLEARTEXT_ORIGIN, null) ==
            runCatching { ServerUrl.origin(url) }.getOrNull()

    fun savePairing(serverUrl: String, token: String,
                    workstationName: String?,
                    expiresAtSeconds: Long = 0L,
                    cleartextOptIn: Boolean = false) {
        val (iv, cipherText) = encrypt(token.toByteArray(Charsets.UTF_8))
        val editor = prefs.edit()
            .putString(KEY_SERVER, serverUrl.trimEnd('/'))
            .putString(KEY_WS, workstationName)
            .putString(KEY_IV, Base64.encodeToString(iv, Base64.NO_WRAP))
            .putString(KEY_TOKEN, Base64.encodeToString(cipherText, Base64.NO_WRAP))
            .putLong(KEY_EXPIRES, expiresAtSeconds)
        if (cleartextOptIn && ServerUrl.isCleartext(serverUrl))
            editor.putString(KEY_CLEARTEXT_ORIGIN, ServerUrl.origin(serverUrl))
        else editor.remove(KEY_CLEARTEXT_ORIGIN)
        editor.apply()
    }

    fun token(): String? {
        if (isExpired()) {
            // Expired pairing: wipe token material, keep the server
            // address + client id so re-pairing is one code entry.
            wipeTokenMaterial()
            return null
        }
        val iv = prefs.getString(KEY_IV, null) ?: return null
        val ct = prefs.getString(KEY_TOKEN, null) ?: return null
        return try {
            String(decrypt(Base64.decode(iv, Base64.NO_WRAP),
                Base64.decode(ct, Base64.NO_WRAP)), Charsets.UTF_8)
        } catch (e: Exception) { null } // key invalidated -> must re-pair
    }

    private fun wipeTokenMaterial() {
        prefs.edit().remove(KEY_IV).remove(KEY_TOKEN)
            .remove(KEY_EXPIRES).apply()
        runCatching {
            KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
                .deleteEntry(ALIAS)
        }
    }

    /**
     * Forget pairing locally: token, expiry, cleartext opt-in and
     * the Keystore key are deleted. Keep clientId so re-pairing is
     * the same client. Server-side revocation is the caller's job
     * (POST /v1/auth/revoke before this, while the token exists).
     */
    fun clear() {
        val client = prefs.getString(KEY_CLIENT, null)
        val server = prefs.getString(KEY_SERVER, null)
        wipeTokenMaterial()
        prefs.edit().clear()
            .putString(KEY_CLIENT, client)
            .putString(KEY_SERVER, server)
            .apply()
    }

    private fun key(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getEntry(ALIAS, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(KeyGenParameterSpec.Builder(ALIAS,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .setRandomizedEncryptionRequired(true)
            .build())
        return gen.generateKey()
    }

    private fun encrypt(plain: ByteArray): Pair<ByteArray, ByteArray> {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        return cipher.iv to cipher.doFinal(plain)
    }

    private fun decrypt(iv: ByteArray, cipherText: ByteArray): ByteArray {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, iv))
        return cipher.doFinal(cipherText)
    }

    private companion object {
        const val ALIAS = "xsx_pairing_token"
        const val KEY_SERVER = "server_url"
        const val KEY_WS = "workstation_name"
        const val KEY_CLIENT = "client_id"
        const val KEY_IV = "token_iv"
        const val KEY_TOKEN = "token_ciphertext"
        const val KEY_EXPIRES = "token_expires_at"
        const val KEY_CLEARTEXT_ORIGIN = "cleartext_optin_origin"
    }
}
