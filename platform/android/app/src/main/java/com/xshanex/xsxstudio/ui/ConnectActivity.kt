package com.xshanex.xsxstudio.ui

import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.google.android.material.button.MaterialButton
import com.google.android.material.textfield.TextInputEditText
import com.xshanex.xsxstudio.R
import com.xshanex.xsxstudio.net.HttpXsxApi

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

        findViewById<MaterialButton>(R.id.pairButton).setOnClickListener {
            val url = normalize(server.text.toString())
            val pairing = code.text.toString().trim()
            if (url == null) { status.text = "Enter the workstation address, e.g. http://192.168.1.10:8765"; return@setOnClickListener }
            if (pairing.isBlank()) { status.text = "Enter the pairing code shown on the workstation."; return@setOnClickListener }
            status.text = "Pairing…"
            val api = HttpXsxApi(url, app.secure.clientId()) { null }
            io({ api.pair(pairing, device.text.toString().ifBlank { "Android phone" }) },
                onOk = { result ->
                    val deviceToken = result.optString("token")
                    if (deviceToken.isBlank()) {
                        status.text = "Workstation did not return a token. Check the code and try again."
                    } else {
                        // Server pair response: {token, client_id, expires_at}
                        app.secure.savePairing(url, deviceToken, null)
                        openMain()
                    }
                },
                onErr = { status.text = "Pairing failed: ${it.message}\nSame Wi-Fi? Is the sync server running on the workstation?" })
        }

        findViewById<MaterialButton>(R.id.tokenButton).setOnClickListener {
            val url = normalize(server.text.toString())
            val pasted = token.text.toString().trim()
            if (url == null || pasted.isBlank()) {
                status.text = "Enter both the workstation address and the token."; return@setOnClickListener
            }
            status.text = "Checking token…"
            val api = HttpXsxApi(url, app.secure.clientId()) { pasted }
            io({ api.health(); api.projects() },
                onOk = { app.secure.savePairing(url, pasted, null); openMain() },
                onErr = { status.text = "Token not accepted: ${it.message}" })
        }

        findViewById<MaterialButton>(R.id.limitsButton).setOnClickListener {
            startActivity(Intent(this, LimitsActivity::class.java))
        }
    }

    private fun normalize(raw: String): String? {
        var url = raw.trim().trimEnd('/')
        if (url.isBlank()) return null
        if (!url.contains("://")) url = "http://$url"
        return if (url.startsWith("http://") || url.startsWith("https://")) url else null
    }

    private fun openMain() {
        startActivity(Intent(this, MainActivity::class.java))
        finish()
    }
}
