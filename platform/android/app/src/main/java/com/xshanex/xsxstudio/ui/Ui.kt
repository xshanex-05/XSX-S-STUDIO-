package com.xshanex.xsxstudio.ui

import android.app.Activity
import android.os.Handler
import android.os.Looper
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.xshanex.xsxstudio.R
import com.xshanex.xsxstudio.XsxApp

val Activity.app: XsxApp get() = application as XsxApp
private val mainHandler = Handler(Looper.getMainLooper())

/** Run [block] on IO pool, deliver result/error on the UI thread. */
fun <T> AppCompatActivity.io(block: () -> T,
                             onOk: (T) -> Unit,
                             onErr: (Throwable) -> Unit = { toast(it.message ?: "Failed") }) {
    app.io.execute {
        try {
            val result = block()
            mainHandler.post { if (!isFinishing && !isDestroyed) onOk(result) }
        } catch (t: Throwable) {
            mainHandler.post { if (!isFinishing && !isDestroyed) onErr(t) }
        }
    }
}

fun Activity.toast(msg: String) =
    Toast.makeText(this, msg, Toast.LENGTH_LONG).show()

fun Activity.chipButton(parent: LinearLayout, label: String,
                        filled: Boolean = false, onClick: () -> Unit): MaterialButton {
    val b = MaterialButton(this, null,
        if (filled) com.google.android.material.R.attr.materialButtonStyle
        else com.google.android.material.R.attr.materialButtonOutlinedStyle)
    b.text = label
    b.minHeight = (48 * resources.displayMetrics.density).toInt()
    b.minWidth = (48 * resources.displayMetrics.density).toInt()
    val lp = LinearLayout.LayoutParams(
        LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT)
    lp.marginEnd = (8 * resources.displayMetrics.density).toInt()
    b.layoutParams = lp
    b.setOnClickListener { onClick() }
    parent.addView(b)
    return b
}

data class Row(val title: String, val sub: String = "", val badge: String = "",
               val key: String = title)

class RowAdapter(private var rows: List<Row>,
                 private val onClick: (Row) -> Unit) :
    RecyclerView.Adapter<RowAdapter.Holder>() {

    class Holder(v: View) : RecyclerView.ViewHolder(v) {
        val title: TextView = v.findViewById(R.id.rowTitle)
        val sub: TextView = v.findViewById(R.id.rowSub)
        val badge: TextView = v.findViewById(R.id.rowBadge)
    }

    fun submit(newRows: List<Row>) { rows = newRows; notifyDataSetChanged() }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): Holder =
        Holder(LayoutInflater.from(parent.context)
            .inflate(R.layout.item_row, parent, false))

    override fun getItemCount() = rows.size

    override fun onBindViewHolder(h: Holder, position: Int) {
        val r = rows[position]
        h.title.text = r.title
        h.sub.text = r.sub
        h.sub.visibility = if (r.sub.isBlank()) View.GONE else View.VISIBLE
        h.badge.text = r.badge
        h.badge.visibility = if (r.badge.isBlank()) View.GONE else View.VISIBLE
        h.itemView.setOnClickListener { onClick(r) }
    }
}

fun humanBytes(n: Long): String = when {
    n <= 0 -> ""
    n < 1024 -> "$n B"
    n < 1024 * 1024 -> "%.1f KB".format(n / 1024.0)
    n < 1024L * 1024 * 1024 -> "%.1f MB".format(n / (1024.0 * 1024))
    else -> "%.2f GB".format(n / (1024.0 * 1024 * 1024))
}
