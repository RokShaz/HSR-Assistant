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
import android.provider.Settings
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer

/** 給 Python 用的窗口。 */
class Bridge(private val context: Context) {

    private val hands get() = HandsService.current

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

    fun ready() = hands != null && (!GameScreen.selected || GameScreen.active)
    fun screenStatus() = GameScreen.status()
    fun permitScreen() = GameScreen.permit()
    fun openScreen(name: String) = hands != null && installed(name) && !locked() && GameScreen.open(context, name)
    fun closeScreen(): Boolean {
        if (!HandsService.idle()) return false
        GameScreen.close()
        return true
    }
    fun gameVisible() = hands?.let { GameScreen.foreground(it).isNotEmpty() && GameScreen.hasFrame() } ?: false
    fun previewScreen(): ByteArray? {
        val service = hands ?: return null
        if (GameScreen.foreground(service).isEmpty()) return null
        val image = GameScreen.frame() ?: return null
        return try {
            if (GameScreen.foreground(service).isEmpty()) return null
            java.io.ByteArrayOutputStream().use {
                image.compress(android.graphics.Bitmap.CompressFormat.JPEG, 78, it)
                it.toByteArray()
            }
        } finally { image.recycle() }
    }

    /** Query the launch policy only. Never mirror, capture or launch anything. */
    @Synchronized
    fun checkDisplay(name: String): String {
        val intent = context.packageManager.getLaunchIntentForPackage(name) ?: return "missing"
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (!context.packageManager.hasSystemFeature(android.content.pm.PackageManager.FEATURE_ACTIVITIES_ON_SECONDARY_DISPLAYS))
            return "unsupported"
        val dm = context.getSystemService(android.hardware.display.DisplayManager::class.java) ?: return "unknown"
        val am = context.getSystemService(ActivityManager::class.java) ?: return "unknown"
        return try {
            val screen = dm.createVirtualDisplay("HSR display check", 1280, 720, 240, null,
                android.hardware.display.DisplayManager.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY)
                ?: return "unknown"
            try {
                if (am.isActivityStartAllowedOnDisplay(context, screen.display.displayId, intent))
                    "allowed" else "denied"
            } finally {
                screen.release()
            }
        } catch (_: SecurityException) {
            "denied"
        } catch (_: RuntimeException) {
            "unknown"
        }
    }

    /** 無障礙功能在系統設定裡有沒有打開；打開了但還沒連上時 ready 會是 false。 */
    fun enabled(): Boolean {
        val list = Settings.Secure.getString(context.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES) ?: ""
        return list.contains(context.packageName + "/")
    }

    fun installed(name: String) = context.packageManager.getLaunchIntentForPackage(name) != null

    fun launch(name: String): Boolean {
        if (GameScreen.selected) return GameScreen.launch(name)
        val intent = context.packageManager.getLaunchIntentForPackage(name) ?: return false
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        (hands ?: context).startActivity(intent)
        return true
    }

    fun home() { if (!GameScreen.selected) context.startActivity(
        Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
    ) }

    fun foreground() = hands?.foreground() ?: ""
    fun grab(height: Int) = hands?.grab(height)
    fun touch(points: FloatArray, time: Int, hold: Int) = hands?.touch(points, time, hold) ?: false

    /** 玩家自己的手指幾毫秒前碰過螢幕；沒有就是 -1。 */
    fun personAgo(): Long = if (GameScreen.selected) -1L else hands?.personAgo() ?: -1L
    fun stick(cx: Float, cy: Float, x: Float, y: Float) { hands?.stick(cx, cy, x, y) }
    fun letGo() { hands?.letGo() }
    fun show(text: String, waiting: Boolean) { hands?.show(text, waiting) }
    fun hide() { hands?.hide() }
    fun signBox() = if (GameScreen.selected) null else hands?.signBox()
    fun failure() = hands?.failure ?: "無障礙功能沒有打開"

    fun takeStop(): Boolean {
        val pressed = (GameScreen.selected && !GameScreen.active) || (hands?.stopPressed ?: false)
        hands?.stopPressed = false
        return pressed
    }

    fun takeResume(): Boolean {
        val pressed = hands?.resumePressed ?: false
        hands?.resumePressed = false
        return pressed
    }

    fun takeInterrupted(): Boolean {
        val value = hands?.interrupted ?: false
        hands?.interrupted = false
        return value
    }

    /** 每天幾點叫醒（HH:MM），空的是取消。 */
    fun alarm(clock: String) = Alarm.set(context, clock)

    /** 螢幕關著，或還停在鎖定畫面。 */
    fun locked() = context.getSystemService(KeyguardManager::class.java).isKeyguardLocked ||
        !context.getSystemService(PowerManager::class.java).isInteractive

    /** 把螢幕叫醒；沒有設密碼的話順便解開。 */
    fun wake() = (hands ?: context).startActivity(Intent(context, WakeActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))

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

    fun openSettings(which: String) {
        val intent = when (which) {
            "hands" -> Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)
            else -> Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + context.packageName))
        }
        context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    /** 打開系統的分享選單，把紀錄檔傳出去。要不要傳、傳給誰都由玩家選。 */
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
