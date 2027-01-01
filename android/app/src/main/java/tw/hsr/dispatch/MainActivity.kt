package tw.hsr.dispatch

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.SystemClock
import android.view.View
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.TextView
import kotlin.concurrent.thread

/** 手機版的畫面：和電腦版同一個網頁，只是由手機自己提供。 */
class MainActivity : Activity() {
    private lateinit var frame: FrameLayout
    private lateinit var hint: TextView
    private var web: WebView? = null
    private var address: String? = null
    private var lab: LabWindow? = null
    private var visible = false
    private val lost = ArrayDeque<Long>()      // 網頁最近幾次被系統收掉的時間

    @SuppressLint("SetTextI18n")
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        Alarm.back(applicationContext)
        hint = TextView(this).apply {
            text = "正在準備…第一次打開要多等一下"
            textSize = 16f
            setTextColor(getColor(R.color.sign))
            gravity = android.view.Gravity.CENTER
            setPadding(48, 48, 48, 48)
        }
        frame = FrameLayout(this).apply {
            fitsSystemWindows = true
            setBackgroundColor(getColor(R.color.ground))
            addView(hint, FrameLayout.LayoutParams(-1, -1))
        }
        setContentView(frame)
        thread {
            try {
                val found = Brain.start(applicationContext)
                runOnUiThread { address = found; open() }
            } catch (error: Throwable) {
                runOnUiThread { hint.text = "啟動失敗，把這個畫面截圖回報：\n\n${error.message ?: error}" }
            }
        }
    }

    override fun onStart() {
        super.onStart()
        visible = true
        open()
    }

    /** 切到遊戲後就把網頁收起來，把記憶體留給遊戲；執行中的工作在別的地方跑，不受影響。 */
    override fun onStop() {
        visible = false
        if (lab == null) close()
        super.onStop()
    }

    override fun onDestroy() {
        lab?.dismiss()
        close()
        super.onDestroy()
    }

    private fun close() {
        web?.let { frame.removeView(it); it.destroy() }
        web = null
        hint.visibility = View.VISIBLE
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun open() {
        val page = address ?: return
        if (!visible || web != null) return
        hint.text = "打開畫面中…"
        web = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            setBackgroundColor(getColor(R.color.ground))
            visibility = View.INVISIBLE
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                    if (request.isForMainFrame && request.url.path == "/open-hoyolab" &&
                        request.url.host == "127.0.0.1" && request.url.port == Uri.parse(page).port) {
                        if (lab == null) {
                            val slot = request.url.getQueryParameter("slot")?.toIntOrNull() ?: 1
                            if (slot !in 1..5) return true
                            if (slot != 1 && !androidx.webkit.WebViewFeature.isFeatureSupported(
                                    androidx.webkit.WebViewFeature.MULTI_PROFILE)) {
                                android.widget.Toast.makeText(this@MainActivity,
                                    "這台裝置不支援多重登入，請更新 Android System WebView 或使用位置 1",
                                    android.widget.Toast.LENGTH_LONG).show()
                                return true
                            }
                            lab = LabWindow(this@MainActivity, slot) { result ->
                                val origin = Uri.parse(view.url ?: "")
                                if (view === web && origin.host == "127.0.0.1" && origin.port == Uri.parse(page).port) {
                                    view.evaluateJavascript("window.labPreview(JSON.parse(" +
                                        org.json.JSONObject.quote(result) + "))", null)
                                }
                            }.also { dialog ->
                                dialog.setOnDismissListener { lab = null }
                                dialog.show()
                            }
                        }
                        return true
                    }
                    if (request.url.host == "127.0.0.1") return false
                    if (request.url.scheme == "https") startActivity(Intent(Intent.ACTION_VIEW, request.url))
                    return true
                }

                override fun onPageFinished(view: WebView, url: String) {
                    view.visibility = View.VISIBLE
                    hint.visibility = View.GONE
                }

                /** 記憶體不夠時系統會收掉網頁：重開一個就好，不能讓整個 App 跟著關掉。 */
                override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                    if (view !== web) { view.destroy(); return true }
                    close()
                    val now = SystemClock.elapsedRealtime()
                    lost.addLast(now)
                    while (now - lost.first() > 180_000) lost.removeFirst()
                    if (lost.size < 3) open() else {
                        // 網頁元件壞掉時的退路：同一個畫面也能用手機的瀏覽器開
                        hint.text = "App 裡的網頁元件一直被系統關掉。\n\n點這裡改用瀏覽器打開同一個畫面。\n到 Play 商店更新「Android System WebView」通常就會好。"
                        hint.setOnClickListener { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(page))) }
                    }
                    return true
                }
            }
            loadUrl(page)
        }
        frame.addView(web, FrameLayout.LayoutParams(-1, -1))
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() = moveTaskToBack(true).let { }
}
