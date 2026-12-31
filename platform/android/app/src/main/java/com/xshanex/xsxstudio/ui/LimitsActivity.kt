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
            • Browse and inspect projects, scenes, characters, assets and shots
            • Play preview frame sequences and finished exports
            • Lightweight timeline edits: keyframe time/value, shot status
            • Import phone images and audio into a project
            • Start, monitor and cancel renders on the workstation
            • Download exports, work offline from cache, keep unsaved drafts

            ON THE WORKSTATION ONLY (heavy work)
            • Blender scene editing, sculpting, rigging and weight painting
            • Cloth / hair / physics simulation and baking
            • Final-quality rendering and encoding
            • Large asset processing (meshes, textures, .blend files)

            Why: a phone GPU and battery cannot run the full studio.
            This app is a companion, not a squeezed desktop and not a
            website wrapper. Edits made here sync back; if the
            workstation copy changed first, you choose which version
            wins — nothing is silently overwritten.

            Offline edits are drafts on this phone until sync succeeds.
            Pairing tokens are encrypted in the Android Keystore.
        """.trimIndent()
    }
}
