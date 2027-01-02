package com.xshanex.xsxstudio.ui

import android.graphics.Bitmap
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
    private var currentBitmap: Bitmap? = null
    private var index = 0
    private var playing = false
    private var loop = true
    private var speed = 1.0
    private val handler = Handler(Looper.getMainLooper())
    private val tick = object : Runnable {
        override fun run() {
            if (!playing || frames.isEmpty()) return
            if (index >= frames.size - 1 && !loop) {
                setPlaying(false); return
            }
            show((index + 1) % frames.size)
            handler.postDelayed(this, frameDelayMs())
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

        playButton.setOnClickListener {
            // Replay from the start when parked on the last frame
            // with loop off, instead of appearing stuck.
            if (!playing && !loop && frames.isNotEmpty() &&
                index >= frames.size - 1) show(0)
            setPlaying(!playing)
        }
        val loopButton = findViewById<MaterialButton>(R.id.loopButton)
        loopButton.setOnClickListener {
            loop = !loop
            loopButton.text = if (loop) "Loop on" else "Loop off"
        }
        val speedButton = findViewById<MaterialButton>(R.id.speedButton)
        speedButton.setOnClickListener {
            speed = when (speed) { 1.0 -> 2.0; 2.0 -> 0.5; else -> 1.0 }
            speedButton.text = when (speed) {
                2.0 -> "2× speed"; 0.5 -> "0.5× speed"; else -> "1× speed"
            }
            if (playing) setPlaying(true) // re-arm tick at new rate
        }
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
        if (playing) handler.postDelayed(tick, frameDelayMs())
    }

    /** Finite, sane fps or the 24fps default. NaN/Infinity from a
     * server or a stale fps.txt must never reach the delay math
     * (1000/Infinity = 0ms busy loop, index/NaN = NaN label). */
    private fun sanitizedFps(value: Double?): Double =
        value?.takeIf { it.isFinite() && it in 1.0..60.0 } ?: 24.0

    private fun frameDelayMs(): Long =
        (1000.0 / (sanitizedFps(fps) * speed)).toLong()
            .coerceAtLeast(1L)

    /** Decode bounds first, then downsample: a full-size render
     * frame (e.g. 3840x2160) decoded raw per tick can OOM the
     * player. Cap the decoded bitmap at ~1920px on the long side. */
    private fun decodeSampled(file: File): Bitmap? {
        val bounds = BitmapFactory.Options().apply {
            inJustDecodeBounds = true
        }
        BitmapFactory.decodeFile(file.absolutePath, bounds)
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / sample > 1920) {
            sample *= 2
        }
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        return BitmapFactory.decodeFile(file.absolutePath, opts)
    }

    private fun show(i: Int) {
        if (frames.isEmpty()) return
        index = i.coerceIn(0, frames.size - 1)
        decodeSampled(frames[index])?.let { bitmap ->
            image.setImageBitmap(bitmap)
            currentBitmap?.recycle()
            currentBitmap = bitmap
        }
        scrub.progress = index
        val safeFps = sanitizedFps(fps)
        label.text = "Frame ${index + 1} / ${frames.size} · " +
            "%.2fs @ $safeFps fps".format(index / safeFps)
    }

    /** Offline replay from the frame cache. True when frames exist. */
    private fun playCached(cacheKey: String): Boolean {
        val dir = File(app.cache.framesDir, cacheKey)
        val cached = dir.listFiles()
            ?.filter { it.name.startsWith("frame_") && it.length() > 0 }
            ?.sortedBy { it.name } ?: emptyList()
        if (cached.isEmpty()) return false
        fps = sanitizedFps(File(dir, "fps.txt").takeIf { it.exists() }
            ?.readText()?.trim()?.toDoubleOrNull())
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
            File(dir, "fps.txt").writeText(sanitizedFps(remoteFps).toString())
            remoteFps to files
        }, onOk = { (remoteFps, files) ->
            fps = sanitizedFps(remoteFps)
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
