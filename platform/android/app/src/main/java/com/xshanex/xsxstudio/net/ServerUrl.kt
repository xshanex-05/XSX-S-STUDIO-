package com.xshanex.xsxstudio.net

import java.net.URI

/**
 * Workstation address rules — the transport security gate.
 *
 * HTTPS is the default: an address typed without a scheme becomes
 * https://. Plain http:// (cleartext) is never used silently:
 *
 *  - it requires an explicit opt-in for that exact origin, given
 *    after the warning dialog in ConnectActivity and stored in
 *    SecureStore;
 *  - even with opt-in it is only allowed to a private / loopback /
 *    link-local / .local host (the user's own LAN). A public
 *    cleartext host is refused outright, so the pairing code and
 *    the bearer token are never sent unencrypted over the internet;
 *  - URLs with embedded credentials (user:pass@host), a query or a
 *    fragment are refused as a base address.
 *
 * The network security config must still permit cleartext at the OS
 * level for the LAN opt-in to function at all (Android cannot scope
 * it dynamically per host); this gate is the enforcement point and
 * it defaults to deny. HttpXsxApi re-checks every request URL
 * against the paired origin, so a server-supplied absolute URL can
 * never redirect the Authorization header to another host.
 */
object ServerUrl {

    /** Add https:// when no scheme was typed; trim trailing slash. */
    fun normalize(raw: String): String? {
        var url = raw.trim().trimEnd('/')
        if (url.isBlank()) return null
        if (!url.contains("://")) url = "https://$url"
        val uri = runCatching { URI(url) }.getOrNull() ?: return null
        if (uri.scheme != "https" && uri.scheme != "http") return null
        if (uri.host.isNullOrBlank()) return null
        if (uri.userInfo != null || uri.query != null ||
            uri.fragment != null) return null
        if (uri.port == 0 || uri.port > 65535) return null
        return url
    }

    fun isCleartext(url: String): Boolean =
        runCatching { URI(url).scheme == "http" }.getOrDefault(false)

    /** scheme://host[:port] — the unit a cleartext opt-in covers. */
    fun origin(url: String): String {
        val uri = URI(url)
        val host = uri.host?.lowercase() ?: ""
        val shown = if (host.contains(':')) "[$host]" else host
        return uri.scheme + "://" + shown +
            if (uri.port > 0) ":${uri.port}" else ""
    }

    /**
     * Null when [url] may be used, else the refusal reason.
     * [cleartextOptedIn] must be the stored opt-in for this origin.
     */
    fun refusal(url: String, cleartextOptedIn: Boolean): String? {
        val uri = runCatching { URI(url) }.getOrNull()
            ?: return "That workstation address is not a valid URL."
        if (uri.host.isNullOrBlank())
            return "That workstation address has no host."
        if (uri.userInfo != null)
            return "Remove the username/password from the address; " +
                "pair with the code instead."
        return when (uri.scheme) {
            "https" -> null
            "http" -> when {
                !isPrivateHost(uri.host) ->
                    "Refusing cleartext http:// to a public host: " +
                        "the pairing token would travel unencrypted. " +
                        "Use https:// for anything outside your own LAN."
                !cleartextOptedIn ->
                    "Cleartext http:// needs your explicit opt-in " +
                        "for this workstation first."
                else -> null
            }
            else -> "Only https:// (preferred) or opted-in LAN " +
                "http:// addresses are supported."
        }
    }

    /** True for loopback / RFC1918 / link-local / ULA / .local. */
    fun isPrivateHost(host: String): Boolean {
        val h = host.lowercase().trim('[', ']')
        if (h == "localhost" || h.endsWith(".local")) return true
        if (h == "::1") return true
        // Link-local fe80::/10 — only for a real IPv6 literal.
        // Without the ':' check a public hostname such as
        // fe8evil.example.com would pass as "private" and cleartext
        // http (with the bearer token) would be allowed to it.
        if (h.contains(':') && (h.startsWith("fe8") ||
                h.startsWith("fe9") || h.startsWith("fea") ||
                h.startsWith("feb"))) return true
        if (h.startsWith("fc") || h.startsWith("fd")) {
            // ULA fc00::/7 — only when it really is an IPv6 literal.
            if (h.contains(':')) return true
        }
        val parts = h.split('.')
        if (parts.size != 4) return false
        val octets = parts.map { it.toIntOrNull() ?: return false }
        if (octets.any { it !in 0..255 }) return false
        val (a, b) = octets
        return a == 127 || a == 10 ||
            (a == 172 && b in 16..31) ||
            (a == 192 && b == 168) ||
            (a == 169 && b == 254)
    }
}
