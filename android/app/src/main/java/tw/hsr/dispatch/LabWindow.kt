package tw.hsr.dispatch

import android.annotation.SuppressLint
import android.app.Activity
import android.app.Dialog
import android.os.Bundle
import android.webkit.*
import android.widget.*
import android.view.WindowManager
import org.json.JSONObject

/** Isolated official page. No JavaScript interface, local files or dashboard key. */
class LabWindow(private val owner: Activity, private val preview: (String) -> Unit) :
    Dialog(owner, android.R.style.Theme_Material_Light_NoActionBar) {
    private val site = "https://act.hoyolab.com/app/community-game-records-sea/rpg/"
    private val page = WebView(owner)
    private val read = Button(owner)
    private var ticks = 0

    @SuppressLint("SetJavaScriptEnabled", "SetTextI18n")
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        val layout = LinearLayout(owner).apply {
            orientation = LinearLayout.VERTICAL
            fitsSystemWindows = true
        }
        val origin = TextView(owner).apply { text = "act.hoyolab.com" }
        layout.addView(origin)
        layout.addView(read)
        layout.addView(page, LinearLayout.LayoutParams(-1, 0, 1f))
        layout.addView(Button(owner).apply { text = "返回調度台"; setOnClickListener { dismiss() } })
        setContentView(layout)
        page.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            useWideViewPort = true
            loadWithOverviewMode = true
            builtInZoomControls = true
            displayZoomControls = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
        }
        page.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val url = request.url
                if (url.scheme != "https") return true
                if (!request.isForMainFrame) return false
                val host = url.host ?: return true
                if (url.port !in listOf(-1, 443) ||
                    !(host.endsWith(".hoyolab.com") || host.endsWith(".hoyoverse.com"))) return true
                origin.text = host
                return false
            }
            override fun onPageFinished(view: WebView, url: String) { origin.text = android.net.Uri.parse(url).host }
        }
        read.text = "核對 UID 與區服後，讀取繁中戰績"
        read.setOnClickListener {
            if (page.url?.startsWith(site) != true) return@setOnClickListener
            ticks = 0
            read.isEnabled = false
            val source = owner.assets.open("read.js").bufferedReader().use { it.readText() }
            page.evaluateJavascript(source) { poll() }
        }
        page.loadUrl(site + "index.html?gid=6&lang=zh-tw")
    }

    @SuppressLint("SetTextI18n")
    private fun poll() {
        if (!isShowing) return
        if (++ticks > 1200 || page.url?.startsWith(site) != true) {
            read.text = "回到繁中戰績總覽後重試"
            read.isEnabled = true
            return
        }
        page.evaluateJavascript("window.__hsrRead || null") { raw ->
            if (!isShowing) return@evaluateJavascript
            val result = runCatching { JSONObject(raw) }.getOrNull()
            val done = result?.optJSONObject("done")
            when {
                done != null && page.url?.startsWith(site) == true -> { preview(done.toString()); dismiss() }
                result == null || result.has("error") -> {
                    read.text = result?.optString("error") ?: "請開啟繁中戰績總覽再試"
                    read.isEnabled = true
                }
                else -> {
                    read.text = result.optString("progress")
                    page.postDelayed({ poll() }, 600)
                }
            }
        }
    }

    override fun dismiss() {
        super.dismiss()
        page.stopLoading()
        page.destroy()
    }
}
