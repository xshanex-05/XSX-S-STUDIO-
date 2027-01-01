package com.xshanex.xsxstudio.ui

import android.graphics.BitmapFactory
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.widget.ImageView
import android.widget.SeekBar
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.google.android.material.button.MaterialButton
import com.xshanex.xsxstudio.R
import java.io.File

/**
 * Frame-sequence player. Frames come from the workstation
 * (project preview frames or an export's frames), are cached on
 * disk, then played locally — scrubbing works offline afterwards.
 */
class PreviewActivity : AppCompatActivity() {
    private lateinit var image: ImageView
    private lateinit var label: TextView
    private lateinit var scrub: SeekBar
    private lateinit var playButton: MaterialButton
    private var frames: List<File> = emptyList()
    private var fps = 24.0
    private var index = 0
    private var playing = false
    private val handler = Handler(Looper.getMainLooper())
    private val tick = object : Runnable {
        override fun run() {
            if (!playing || frames.isEmpty()) return
            show((index + 1) % frames.size)
            handler.postDelayed(this, (1000.0 / fps.coerceIn(1.0, 60.0)).toLong())
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_preview)
        image = findViewById(R.id.frameImage)
        label = findViewById(R.id.frameLabel)
        scrub = findViewById(R.id.scrub)
        playButton = findViewById(R.id.playButton)
        findViewById<TextView>(R.id.previewTitle).text =
            intent.getStringExtra(EXTRA_TITLE) ?: "Preview"
        label.text = "Loading frames from workstation…"

        playButton.setOnClickListener { setPlaying(!playing) }
        findViewById<MaterialButton>(R.id.prevButton).setOnClickListener {
            setPlaying(false); if (frames.isNotEmpty()) show((index - 1 + frames.size) % frames.size)
        }
        findViewById<MaterialButton>(R.id.nextButton).setOnClickListener {
            setPlaying(false); if (frames.isNotEmpty()) show((index + 1) % frames.size)
        }
        scrub.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(sb: SeekBar?, progress: Int, fromUser: Boolean) {
                if (fromUser) { setPlaying(false); show(progress) }
            }
            override fun onStartTrackingTouch(sb: SeekBar?) {}
            override fun onStopTrackingTouch(sb: SeekBar?) {}
        })
        loadFrames()
    }

    override fun onPause() { super.onPause(); setPlaying(false) }

    private fun setPlaying(on: Boolean) {
        playing = on && frames.size > 1
        playButton.text = if (playing) "Pause" else "Play"
        handler.removeCallbacks(tick)
        if (playing) handler.postDelayed(tick, (1000.0 / fps).toLong())
    }

    private fun show(i: Int) {
        if (frames.isEmpty()) return
        index = i.coerceIn(0, frames.size - 1)
        BitmapFactory.decodeFile(frames[index].absolutePath)?.let { image.setImageBitmap(it) }
        scrub.progress = index
        label.text = "Frame ${index + 1} / ${frames.size} · " +
            "%.2fs @ $fps fps".format(index / fps)
    }

    /** Offline replay from the frame cache. True when frames exist. */
    private fun playCached(cacheKey: String): Boolean {
        val dir = File(app.cache.framesDir, cacheKey)
        val cached = dir.listFiles()
            ?.filter { it.name.startsWith("frame_") && it.length() > 0 }
            ?.sortedBy { it.name } ?: emptyList()
        if (cached.isEmpty()) return false
        fps = File(dir, "fps.txt").takeIf { it.exists() }
            ?.readText()?.toDoubleOrNull()?.takeIf { it > 0 } ?: fps
        frames = cached
        scrub.max = (cached.size - 1).coerceAtLeast(0)
        show(0)
        label.text = "Offline — cached frames. " + label.text
        return true
    }

    private fun loadFrames() {
        val projectId = intent.getStringExtra(EXTRA_PROJECT_ID)
        val exportProjectId = intent.getStringExtra(EXTRA_EXPORT_PROJECT_ID)
        val cacheKey = ((projectId ?: exportProjectId ?: "preview") +
            if (exportProjectId != null) "-exports" else "-preview")
            .replace(Regex("[^A-Za-z0-9._-]"), "_")
        val api = app.api() ?: run {
            if (!playCached(cacheKey)) label.text =
                "Not connected and no cached frames for this project."
            return
        }
        io({
            val (remoteFps, refs) = when {
                exportProjectId != null -> api.exportFrames(exportProjectId)
                projectId != null -> api.previewFrames(projectId)
                else -> throw IllegalStateException("No project given")
            }
            if (refs.isEmpty()) throw IllegalStateException(
                "No preview frames yet. Start a preview render on the workstation first.")
            val dir = File(app.cache.framesDir, cacheKey).apply { mkdirs() }
            // Cache filename carries the frame sha256: a re-rendered
            // frame is a different file, never replayed stale, and
            // download() verifies the bytes against that sha.
            val files = refs.mapIndexed { i, ref ->
                val ext = ref.path.substringAfterLast('.', "png")
                    .substringBefore('?').take(5)
                val tag = ref.sha256.take(12).ifBlank { "nosha" }
                val dest = File(dir, "frame_%05d-%s.%s".format(i, tag, ext))
                if (!dest.exists() || dest.length() == 0L)
                    api.download(ref.path, dest, ref.sha256)
                dest
            }
            // Prune frames from older renders of this project.
            val keep = files.map { it.name }.toSet()
            dir.listFiles()?.forEach {
                if (it.name.startsWith("frame_") && it.name !in keep)
                    it.delete()
            }
            File(dir, "fps.txt").writeText(remoteFps.toString())
            remoteFps to files
        }, onOk = { (remoteFps, files) ->
            fps = if (remoteFps > 0) remoteFps else 24.0
            frames = files
            scrub.max = (files.size - 1).coerceAtLeast(0)
            show(0)
            setPlaying(true)
        }, onErr = { err ->
            if (!playCached(cacheKey))
                label.text = "Could not load preview: ${err.message}"
        })
    }

    companion object {
        const val EXTRA_PROJECT_ID = "preview_project_id"
        /** Project whose export PNGs to play (exports are per-project). */
        const val EXTRA_EXPORT_PROJECT_ID = "preview_export_project_id"
        const val EXTRA_TITLE = "preview_title"
    }
}
