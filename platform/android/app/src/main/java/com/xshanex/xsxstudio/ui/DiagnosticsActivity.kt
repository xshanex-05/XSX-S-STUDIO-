package com.xshanex.xsxstudio.ui

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Bundle
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.google.android.material.button.MaterialButton
import com.xshanex.xsxstudio.R
import com.xshanex.xsxstudio.net.ApiException
import com.xshanex.xsxstudio.net.ServerUrl
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Connection diagnostics: phone network state, paired transport
 * (https vs opted-in LAN cleartext), token expiry state and a live
 * authenticated GET /v1/health round trip with latency. The token
 * itself is never displayed or logged; only whether one exists in
 * the Keystore-backed store. Failures are classified into the next
 * action (re-pair on 401, check Wi-Fi/server when unreachable).
 */
class DiagnosticsActivity : AppCompatActivity() {
    private lateinit var report: TextView
    private lateinit var runButton: MaterialButton

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_diagnostics)
        report = findViewById(R.id.diagnosticsText)
        runButton = findViewById(R.id.runDiagnosticsButton)
        runButton.setOnClickListener { runChecks() }
        runChecks()
    }

    private fun networkLine(): String {
        val cm = getSystemService(Context.CONNECTIVITY_SERVICE)
            as? ConnectivityManager
            ?: return "Phone network: unknown (no ConnectivityManager)"
        val network = cm.activeNetwork
            ?: return "Phone network: NO active network — join the " +
                "same Wi-Fi as the workstation, or use cached data " +
                "and drafts offline."
        val caps = cm.getNetworkCapabilities(network)
            ?: return "Phone network: connected, capabilities unknown"
        val kind = when {
            caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "Wi-Fi"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) ->
                "Ethernet"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) ->
                "Mobile data (a LAN workstation is usually NOT " +
                    "reachable this way)"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN) -> "VPN"
            else -> "other transport"
        }
        val validated =
            caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
        return "Phone network: $kind" +
            if (validated) " (validated)" else " (not validated)"
    }

    private fun pairingLines(): List<String> {
        val url = app.secure.serverUrl()
        val lines = mutableListOf<String>()
        if (url == null) {
            lines += "Pairing: not paired — pair from the connect screen."
            return lines
        }
        lines += "Workstation: $url"
        lines += when {
            url.startsWith("https://") ->
                "Transport: HTTPS (default, encrypted)"
            ServerUrl.isCleartext(url) &&
                app.secure.isCleartextOptedIn(url) ->
                "Transport: cleartext http on your LAN " +
                    "(explicitly opted in for this exact address; " +
                    "prefer https)"
            ServerUrl.isCleartext(url) ->
                "Transport: cleartext http WITHOUT opt-in — " +
                    "requests will be refused; pair again and " +
                    "accept the warning only on your own LAN."
            else -> "Transport: unrecognized address scheme"
        }
        val exp = app.secure.expiresAt()
        lines += when {
            app.secure.token() == null ->
                "Token: none usable on this phone (expired, " +
                    "revoked or wiped) — pair again. Drafts and " +
                    "cache are kept."
            exp <= 0 ->
                "Token: present, encrypted in Android Keystore; " +
                    "expiry unknown on this phone (pasted token), " +
                    "the workstation still enforces it."
            else -> "Token: present, encrypted in Android " +
                "Keystore; expires " + SimpleDateFormat(
                    "yyyy-MM-dd HH:mm", Locale.US)
                    .format(Date(exp * 1000))
        }
        lines += "Client id: ${app.secure.clientId()}"
        val drafts = app.cache.draftProjectIds().size
        lines += "Offline drafts on this phone: $drafts"
        return lines
    }

    private fun runChecks() {
        runButton.isEnabled = false
        val head = (listOf(networkLine()) + pairingLines())
            .joinToString("\n")
        report.text = head + "\n\nWorkstation health: checking…"
        val api = app.api() ?: run {
            report.text = head + "\n\nWorkstation health: skipped — " +
                "no usable pairing, so no authenticated request " +
                "was sent. Pair again, then re-run."
            runButton.isEnabled = true
            return
        }
        io({
            val started = System.nanoTime()
            val health = api.health()
            val latencyMs = (System.nanoTime() - started) / 1_000_000
            health to latencyMs
        }, onOk = { (health, latencyMs) ->
            report.text = head + "\n\nWorkstation health: OK " +
                "(${latencyMs} ms round trip)\n" +
                "Service: ${health.optString("service", "?")} " +
                "v${health.optString("version", "?")}\n" +
                "Mode: ${health.optString("mode", "?")} · " +
                "manifest v${health.optInt("manifest_version", -1)}\n" +
                "Projects on workstation: " +
                "${health.optInt("projects", -1)}\n" +
                "Server sees this phone as client " +
                health.optString("client_id", "?")
            runButton.isEnabled = true
        }, onErr = { err ->
            val advice = when {
                err is ApiException && err.status == 401 ->
                    "Pairing expired or revoked on the " +
                        "workstation — disconnect in More, then " +
                        "pair again with a fresh code."
                err is ApiException && err.status in 300..399 ->
                    "The address redirects; pair with the final " +
                        "https:// address (redirects are not " +
                        "followed with your token)."
                else ->
                    "Could not reach the workstation. Same Wi-Fi? " +
                        "Is the sync server running there? Is the " +
                        "address/port right? Cached projects, " +
                        "previews and drafts still work offline."
            }
            report.text = head + "\n\nWorkstation health: FAILED\n" +
                "${err.message}\n\n$advice"
            runButton.isEnabled = true
        })
    }
}
