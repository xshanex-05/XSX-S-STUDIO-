package com.xshanex.xsxstudio.ui

import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.widget.TextView
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import com.google.android.material.button.MaterialButton
import com.google.android.material.textfield.TextInputEditText
import com.xshanex.xsxstudio.R
import com.xshanex.xsxstudio.net.HttpXsxApi
import com.xshanex.xsxstudio.net.ServerUrl

/**
 * Pairing. HTTPS is the default (no scheme typed -> https://).
 * Cleartext http:// to a private LAN host needs the explicit
 * warning opt-in below, stored per exact origin; cleartext to a
 * public host is refused outright so the pairing code / token are
 * never sent unencrypted over the internet (see ServerUrl).
 */
class ConnectActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (app.secure.isPaired()) { openMain(); return }
        setContentView(R.layout.activity_connect)

        val server = findViewById<TextInputEditText>(R.id.serverInput)
        val code = findViewById<TextInputEditText>(R.id.codeInput)
        val device = findViewById<TextInputEditText>(R.id.deviceInput)
        val token = findViewById<TextInputEditText>(R.id.tokenInput)
        val status = findViewById<TextView>(R.id.statusText)
        device.setText(Build.MODEL ?: "Android phone")
        app.secure.serverUrl()?.let { server.setText(it) }
        if (app.secure.expiresAt() == 0L && app.secure.serverUrl() != null)
            status.text = "Not paired (new, expired, revoked or " +
                "disconnected). Enter a fresh pairing code to " +
                "connect. Offline drafts are kept on this phone."

        findViewById<MaterialButton>(R.id.pairButton).setOnClickListener {
            val url = ServerUrl.normalize(server.text.toString())
            val pairing = code.text.toString().trim()
            if (url == null) {
                status.text = "Enter the workstation address, " +
                    "e.g. https://192.168.1.10:8765"
                return@setOnClickListener
            }
            if (pairing.isBlank()) {
                status.text = "Enter the pairing code shown on the workstation."
                return@setOnClickListener
            }
            withTransportConsent(url, status) { optIn ->
                status.text = "Pairing…"
                val api = HttpXsxApi(url, app.secure.clientId(),
                    allowCleartext = optIn) { null }
                io({ api.pair(pairing,
                        device.text.toString().ifBlank { "Android phone" }) },
                    onOk = { result ->
                        val deviceToken = result.optString("token")
                        if (deviceToken.isBlank()) {
                            status.text = "Workstation did not return a token. " +
                                "Check the code and try again."
                        } else {
                            // {token, client_id, expires_at} — expiry
                            // is stored and enforced on this phone.
                            app.secure.savePairing(url, deviceToken, null,
                                expiresAtSeconds =
                                    result.optDouble("expires_at", 0.0).toLong(),
                                cleartextOptIn = optIn)
                            code.setText("")
                            openMain()
                        }
                    },
                    onErr = { status.text = "Pairing failed: ${it.message}\n" +
                        "Same Wi-Fi? Is the sync server running on the workstation?" })
            }
        }

        findViewById<MaterialButton>(R.id.tokenButton).setOnClickListener {
            val url = ServerUrl.normalize(server.text.toString())
            val pasted = token.text.toString().trim()
            if (url == null || pasted.isBlank()) {
                status.text = "Enter both the workstation address and the token."
                return@setOnClickListener
            }
            withTransportConsent(url, status) { optIn ->
                status.text = "Checking token…"
                val api = HttpXsxApi(url, app.secure.clientId(),
                    allowCleartext = optIn) { pasted }
                io({ api.health(); api.projects() },
                    onOk = {
                        // Pasted token: expiry unknown on this phone;
                        // the server still enforces it (401 -> re-pair).
                        app.secure.savePairing(url, pasted, null,
                            expiresAtSeconds = 0L, cleartextOptIn = optIn)
                        token.setText("")
                        openMain()
                    },
                    onErr = { status.text = "Token not accepted: ${it.message}" })
            }
        }

        findViewById<MaterialButton>(R.id.limitsButton).setOnClickListener {
            startActivity(Intent(this, LimitsActivity::class.java))
        }
    }

    /**
     * Run [action] only when transport policy allows [url]:
     * https immediately; LAN http only after the warning dialog's
     * explicit opt-in (or a previously stored opt-in for this exact
     * origin); public http never.
     */
    private fun withTransportConsent(url: String, status: TextView,
                                     action: (Boolean) -> Unit) {
        if (!ServerUrl.isCleartext(url)) { action(false); return }
        ServerUrl.refusal(url, cleartextOptedIn = true)?.let {
            status.text = it; return
        }
        if (app.secure.isCleartextOptedIn(url)) { action(true); return }
        AlertDialog.Builder(this)
            .setTitle("Cleartext connection warning")
            .setMessage(
                "${ServerUrl.origin(url)} uses http://, not https://.\n\n" +
                "The pairing code, the device token and your project " +
                "data would travel unencrypted. Anyone on this network " +
                "could read or reuse them.\n\n" +
                "Only continue on your own trusted Wi-Fi/LAN, with the " +
                "workstation's insecure-LAN mode deliberately enabled. " +
                "Prefer https:// whenever the workstation has a " +
                "certificate this phone trusts.\n\n" +
                "This opt-in is stored for this exact address only " +
                "and removed when you disconnect.")
            .setPositiveButton("I understand — use http on my LAN") { _, _ ->
                action(true)
            }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun openMain() {
        startActivity(Intent(this, MainActivity::class.java))
        finish()
    }
}
