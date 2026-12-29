package tw.hsr.dispatch

import android.app.ActivityManager
import android.app.KeyguardManager
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Debug
import android.os.PowerManager
import android.graphics.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer

/** 給 Python 用的窗口。 */
class Bridge(private val context: Context) {

    @Volatile private var interrupted = false

    private val localProvider by lazy {
        val name = "tw.hsr.dispatch.visionx86"
        val pm = context.packageManager
        val provider = pm.resolveContentProvider(name, 0)
        if (context.packageName in setOf("tw.hsr.dispatch.puzzlelab", "tw.hsr.dispatch.debug") &&
            provider?.packageName == name &&
            pm.checkSignatures(context.packageName, name) == android.content.pm.PackageManager.SIGNATURE_MATCH)
            Uri.parse("content://$name") else null
    }

    fun puzzleRead(prompt: String, rgb: String, w: Int, h: Int): String {
        val uri = localProvider ?: return DeviceVision.predict(context, prompt, rgb, w, h)
        val bundle = android.os.Bundle().apply {
            putInt("w", w)
            putInt("h", h)
            putByteArray("rgb", android.util.Base64.decode(rgb, android.util.Base64.NO_WRAP))
        }
        return context.contentResolver.call(uri, "read", prompt, bundle)?.getString("result") ?: "{}"
    }

    fun puzzleCancel() {
        val uri = localProvider ?: return DeviceVision.stop()
        context.contentResolver.call(uri, "cancel", null, null)
    }

    fun ready() = GameScreen.active
    fun screenStatus() = GameScreen.status()
    fun permitScreen() = GameScreen.permit()
    fun openScreen(name: String) = installed(name) && !locked() && GameScreen.open(context, name)
    fun closeScreen(): Boolean {
        GameScreen.close()
        return true
    }
    fun gameVisible() = GameScreen.foreground().isNotEmpty() && GameScreen.hasFrame()
    fun previewScreen(): ByteArray? {
        if (GameScreen.foreground().isEmpty()) return null
        val image = GameScreen.frame() ?: return null
        return try {
            if (GameScreen.foreground().isEmpty()) return null
            java.io.ByteArrayOutputStream().use {
                image.compress(android.graphics.Bitmap.CompressFormat.JPEG, 78, it)
                it.toByteArray()
            }
        } finally { image.recycle() }
    }

    fun installed(name: String) = context.packageManager.getLaunchIntentForPackage(name) != null
    fun launch(name: String) = GameScreen.launch(name)
    fun foreground() = GameScreen.foreground()
    fun beginInput(): Boolean {
        interrupted = false
        return gameVisible() && GameScreen.begin()
    }
    fun cancelInput() = GameScreen.cancel()

    class Frame(val width: Int, val height: Int, val realWidth: Int, val realHeight: Int, val pixels: ByteArray)
    @Synchronized fun grab(height: Int): Frame? {
        if (height !in 1..2160 || !gameVisible()) return null
        val full = GameScreen.frame() ?: return null
        try {
            val width = full.width * height / full.height
            val page = Bitmap.createScaledBitmap(full, width, height, true)
            try {
                val bytes = ByteBuffer.allocate(width * height * 4)
                page.copyPixelsToBuffer(bytes)
                if (!gameVisible()) return null
                return Frame(width, height, full.width, full.height, bytes.array())
            } finally { if (page !== full) page.recycle() }
        } finally { full.recycle() }
    }

    fun touch(points: FloatArray, time: Int, hold: Int) = GameScreen.touch(points, time, hold)
    fun stick(cx: Float, cy: Float, x: Float, y: Float) {
        if (!GameScreen.steer(floatArrayOf(cx, cy, x, y))) interrupted = true
    }
    fun letGo() { GameScreen.steer(floatArrayOf()) }
    fun takeInterrupted(): Boolean {
        val value = interrupted
        interrupted = false
        return value
    }
    fun failure() = "無法確認 Shizuku 虛擬螢幕上的遊戲畫面"
    fun takeStop() = !GameScreen.active
    // The dashboard is on a separate display. It never covers the game.
    fun signBox(): IntArray? = null
    fun personAgo() = -1L
    @Volatile private var message = ""
    fun notice() = message
    fun show(text: String, waiting: Boolean) { message = if (waiting) "等待確認 · $text" else text }
    fun hide() { message = "" }

    /** 每天幾點叫醒（HH:MM），空的是取消。 */
    fun alarm(clock: String) = Alarm.set(context, clock)

    /** 螢幕關著，或還停在鎖定畫面。 */
    fun locked() = context.getSystemService(KeyguardManager::class.java).isKeyguardLocked ||
        !context.getSystemService(PowerManager::class.java).isInteractive

    /** 把螢幕叫醒；沒有設密碼的話順便解開。 */
    fun wake() = context.startActivity(Intent(context, WakeActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))

    private val stay by lazy { context.getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "hsr:wait").apply { setReferenceCounted(false) } }

    /** 等玩家解鎖的時候手機不要睡著；0 是不用等了。 */
    fun awake(seconds: Int) { if (seconds > 0) stay.acquire(seconds * 1000L) else if (stay.isHeld) stay.release() }

    /** 把兌換碼放進剪貼簿，遊戲裡按「貼上」就有。 */
    fun copy(text: String): Boolean = try {
        (context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("code", text))
        true
    } catch (error: RuntimeException) {
        false
    }

    /** 打開系統的分享選單，把紀錄檔傳出去。要不要傳、傳給誰都由玩家選。 */
    @Suppress("DEPRECATION")
    fun installUpdate(): String {
        val pm = context.packageManager
        val apk = File(context.filesDir, "root/update.apk")
        val update = pm.getPackageArchiveInfo(apk.path, android.content.pm.PackageManager.GET_SIGNING_CERTIFICATES)
            ?: return "無法讀取 APK，請重新下載。"
        val current = pm.getPackageInfo(context.packageName, android.content.pm.PackageManager.GET_SIGNING_CERTIFICATES)
        if (update.packageName != context.packageName || update.longVersionCode <= current.longVersionCode)
            return "套件名稱或版本碼不符，已取消安裝。"
        val signer = update.signingInfo?.apkContentsSigners?.singleOrNull() ?: return "無法驗證更新簽章。"
        if (signer != current.signingInfo?.apkContentsSigners?.singleOrNull())
            return "更新簽章與本機不同，已取消安裝。請保留原有資料。"
        if (!pm.canRequestPackageInstalls()) {
            context.startActivity(Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:" + context.packageName)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            return "若要安裝，請允許此來源，返回後再按安裝。"
        }
        val uri = Uri.Builder().scheme("content").authority("${context.packageName}.report")
            .appendPath("installer").appendPath("update.apk").build()
        context.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_GRANT_READ_URI_PERMISSION))
        return "請在 Android 系統安裝畫面確認。"
    }

    fun share(path: String) {
        val uri = Uri.Builder().scheme("content").authority("${context.packageName}.report")
            .appendPath(File(path).name).build()
        val intent = Intent(Intent.ACTION_SEND).setType("application/zip").putExtra(Intent.EXTRA_STREAM, uri)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        context.startActivity(Intent.createChooser(intent, "分享執行紀錄").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    /** 系統記得的最近幾次 App 為什麼結束：閃退、記憶體不夠、被你滑掉…。 */
    fun exits(): String {
        val rows = JSONArray()
        for (info in context.getSystemService(ActivityManager::class.java).getHistoricalProcessExitReasons(context.packageName, 0, 6)) {
            rows.put(JSONObject().put("at", info.timestamp).put("process", info.processName).put("reason", info.reason).put("status", info.status)
                .put("pss", info.pss).put("rss", info.rss).put("about", info.description ?: ""))
        }
        return rows.toString()
    }

    /** 記憶體用量（MB）：Java 用了多少、上限多少，其他元件用了多少，整支手機還剩多少。 */
    fun memory(): String {
        val run = Runtime.getRuntime()
        val phone = ActivityManager.MemoryInfo().also { context.getSystemService(ActivityManager::class.java).getMemoryInfo(it) }
        val mb = 1048576L
        return "java ${(run.totalMemory() - run.freeMemory()) / mb}/${run.maxMemory() / mb} native ${Debug.getNativeHeapAllocatedSize() / mb} free ${phone.availMem / mb}"
    }

    /** Python 自己解不開的圖片（WebP、交錯的 PNG…）交給系統解。前 8 個位元組是寬和高，接著每個像素的 RGBA（顏色已經乘過透明度）。 */
    fun picture(data: ByteArray): ByteArray? = try {
        val size = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(data, 0, data.size, size)
        if (size.outWidth <= 0 || size.outWidth.toLong() * size.outHeight > 20_000_000L) null
        else BitmapFactory.decodeByteArray(data, 0, data.size)?.let { map ->
            val out = ByteBuffer.allocate(8 + map.width * map.height * 4)
            out.putInt(map.width).putInt(map.height)
            map.copyPixelsToBuffer(out)
            map.recycle()
            out.array()
        }
    } catch (e: Throwable) { null }

    fun device() = "${android.os.Build.MANUFACTURER} ${android.os.Build.MODEL}, Android ${android.os.Build.VERSION.RELEASE}"
}
