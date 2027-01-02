package com.xshanex.xsxstudio.ui

import android.os.Bundle
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.xshanex.xsxstudio.R

/** Heavy-limit disclosure: honest about what a phone companion is. */
class LimitsActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_limits)
        findViewById<TextView>(R.id.limitsText).text = """
            What this phone can and cannot do

            ON THIS PHONE
            • Create 2D, 3D and Hybrid projects (needs connection)
            • Browse and inspect projects, scenes, characters, assets and shots
            • Overview edits: rename, project status, fps/duration
            • Storyboard: add, edit and delete shots, set shot status
            • Timeline: add, edit and delete keyframes on existing motions
            • Play preview frame sequences and finished exports
              (scrub, loop on/off, 0.5×/1×/2× speed; portrait and
              landscape layouts)
            • Import phone images, audio and video into a project
              (streamed, sha256-verified, never loaded whole into
              memory)
            • Start (preview/final, frame range), monitor and cancel renders
            • Download exports and assets (sha256-verified)
            • Work offline from cache; edits stay as drafts until Sync
            • Review unsynced drafts and run connection diagnostics
              (More tab)

            ON THE WORKSTATION ONLY (heavy work)
            • Blender scene editing, sculpting, rigging and weight painting
            • Creating scenes, characters, rigs and motions
            • Cloth / hair / physics simulation and baking
            • Final-quality rendering and encoding
            • Large asset processing (meshes, textures, .blend files)

            Why: a phone GPU and battery cannot run the full studio.
            This app is a companion, not a squeezed desktop and not a
            website wrapper.

            OFFLINE LIMITS
            • Cached projects, previews and drafts work offline.
            • Creating a project, starting a render, importing and
              downloading need the workstation connection.
            • The last keyframe of a track cannot be deleted.
            • Renders report status only — the server sends no
              progress percentage, so none is invented here.
            • Preview is a PNG frame sequence, not video playback.
              Imported video is stored as a project asset for the
              workstation; this phone does not play or edit it.
            • Diagnostics can only test the paired workstation
              address; it cannot fix Wi-Fi, firewall or a stopped
              sync server on the workstation.

            SYNC AND CONFLICTS
            Edits are drafts on this phone until Sync succeeds. If
            the workstation copy changed first, you choose: keep
            yours, take the workstation copy, or decide later —
            nothing is silently overwritten. Drafts that add or
            delete shots push your whole phone manifest, so Keep
            mine there replaces workstation changes since your base.

            CONNECTION AND TOKEN
            • HTTPS by default. Cleartext http works only to a
              private LAN address after an explicit warning opt-in
              for that exact address; it is refused to public hosts,
              so the token is never sent unencrypted over the
              internet. On your LAN, cleartext can still be read by
              others on that network — prefer https.
            • A self-signed workstation certificate is not trusted
              automatically.
            • The pairing token is encrypted with an Android
              Keystore key, expires, and is revoked on the
              workstation when you disconnect. Backup and device
              transfer are disabled for this app, so reinstalling
              or moving phones means pairing again.
        """.trimIndent()
    }
}
