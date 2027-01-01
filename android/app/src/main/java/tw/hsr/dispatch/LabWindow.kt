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
class LabWindow(private val owner: Activity, private val slot: Int, private val preview: (String) -> Unit) :
    Dialog(owner, android.R.style.Theme_Material_Light_NoActionBar) {
    private val site = "https://act.hoyolab.com/app/community-game-records-sea/rpg/"
    private val page = WebView(owner)
    private val read = Button(owner)
    private val overview = site + "index.html?gid=6&lang=zh-tw#/hsr?id=1002"
    private val mode = Button(owner)
    private var desktop = true
    private val prompt = "核對 UID 與區服後，讀取繁中戰績"
    private var ticks = 0

    @SuppressLint("SetJavaScriptEnabled", "SetTextI18n")
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        if (slot != 1) {
            try {
                androidx.webkit.WebViewCompat.setProfile(page, "hsr-lab-$slot")
            } catch (_: RuntimeException) {
                Toast.makeText(owner, "無法開啟獨立登入位置，已停止載入。", Toast.LENGTH_LONG).show()
                page.post { dismiss() }
                return
            }
        }
        window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        val layout = LinearLayout(owner).apply {
            orientation = LinearLayout.VERTICAL
            fitsSystemWindows = true
        }
        val origin = TextView(owner).apply { text = "act.hoyolab.com" }
        layout.addView(origin)
        layout.addView(read)
        layout.addView(page, LinearLayout.LayoutParams(-1, 0, 1f))
        val footer = LinearLayout(owner)
        layout.addView(footer)
        footer.addView(mode, LinearLayout.LayoutParams(0, -2, 1f))
        footer.addView(Button(owner).apply { text = "返回調度台"; setOnClickListener { dismiss() } },
            LinearLayout.LayoutParams(0, -2, 1f))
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
        // On phones the detail route replaces the UID and overview. The reader
        // requires the desktop layout, where both stay visible for every card.
        val mobileAgent = page.settings.userAgentString
        val desktopAgent = mobileAgent.replace(Regex("[(][^)]*[)]"), { match ->
            if (match.value.contains("Android")) "(X11; Linux x86_64)" else match.value
        }).replace(" Mobile ", " ")
        fun loadLayout() {
            read.isEnabled = false
            read.text = "載入官方戰績中，請稍候"
            mode.text = if (desktop) "手機版登入／查看" else "電腦版讀取"
            page.settings.userAgentString = if (desktop) desktopAgent else mobileAgent
            page.loadUrl(overview)
        }
        mode.setOnClickListener { desktop = !desktop; loadLayout() }
        page.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val url = request.url
                if (url.scheme != "https") return true
                if (!request.isForMainFrame) return false
                val host = url.host ?: return true
                if (url.port !in listOf(-1, 443) ||
                    !(host.endsWith(".hoyolab.com") || host.endsWith(".hoyoverse.com"))) return true
                origin.text = "登入位置 $slot · $host"
                return false
            }
            override fun onPageFinished(view: WebView, url: String) {
                origin.text = "登入位置 $slot · " + android.net.Uri.parse(url).host
                if (!mode.isEnabled) return
                read.isEnabled = desktop && url.startsWith(site)
                read.text = when {
                    !desktop -> "登入後按下方「電腦版讀取」"
                    !read.isEnabled -> "請在官方頁完成登入"
                    else -> prompt
                }
            }
        }
        read.setOnClickListener {
            if (page.url?.startsWith(site) != true) return@setOnClickListener
            mode.isEnabled = false
            ticks = 0
            read.isEnabled = false
            val source = owner.assets.open("read.js").bufferedReader().use { it.readText() }
            page.evaluateJavascript(source) { poll() }
        }
        loadLayout()
    }

    @SuppressLint("SetTextI18n")
    private fun poll() {
        if (!isShowing) return
        if (++ticks > 1200 || page.url?.startsWith(site) != true) {
            read.text = "回到繁中戰績總覽後重試"
            mode.isEnabled = true
            read.isEnabled = true
            return
        }
        page.evaluateJavascript("window.__hsrRead || null") { raw ->
            if (!isShowing) return@evaluateJavascript
            val result = runCatching { JSONObject(raw) }.getOrNull()
            val done = result?.optJSONObject("done")
            when {
                done != null && page.url?.startsWith(site) == true -> { preview(done.put("slot",slot).toString()); dismiss() }
                result == null || result.has("error") -> {
                    read.text = result?.optString("error") ?: "請開啟繁中戰績總覽再試"
                    mode.isEnabled = true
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
