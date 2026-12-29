package tw.hsr.dispatch

import android.content.*
import android.content.pm.PackageManager
import android.graphics.*
import android.media.Image
import android.media.ImageReader
import android.os.*
import android.view.Display
import android.view.accessibility.AccessibilityWindowInfo
import rikka.shizuku.Shizuku
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** One opt-in session. A lost session stays blocked until explicitly closed. */
object GameScreen {
    @Volatile private var id = Display.DEFAULT_DISPLAY
    @Volatile private var service: IGameScreen? = null
    @Volatile private var game = ""
    @Volatile private var connection: ServiceConnection? = null
    private var args: Shizuku.UserServiceArgs? = null
    private val lock = Any()
    private var reader: ImageReader? = null
    private var latest: Image? = null
    private val worker by lazy { Handler(HandlerThread("game-frames").apply { start() }.looper) }
    val selected get() = id != Display.DEFAULT_DISPLAY
    val active get() = id > 0 && service?.asBinder()?.isBinderAlive == true && Shizuku.pingBinder()
    val displayId get() = id

    fun status(): String = try {
        when {
            selected -> if (active) "active" else "lost"
            !Shizuku.pingBinder() -> "offline"
            Shizuku.getVersion() < 13 -> "old"
            Shizuku.checkSelfPermission() != PackageManager.PERMISSION_GRANTED -> "permission"
            Shizuku.getUid() != 2000 -> "adb"
            else -> "ready"
        }
    } catch (_: Exception) { if (selected) "lost" else "offline" }

    fun permit() {
        if (status() == "permission") Shizuku.requestPermission(731)
    }

    @Synchronized fun open(context: Context, name: String): Boolean {
        if (status() != "ready" || !HandsService.idle()) return false
        val bound = CountDownLatch(1)
        val link = object : ServiceConnection {
            override fun onServiceConnected(c: ComponentName, b: IBinder) {
                if (connection !== this) return
                service = IGameScreen.Stub.asInterface(b)
                bound.countDown()
            }
            override fun onServiceDisconnected(c: ComponentName) {
                if (connection === this) service = null
                bound.countDown()
            }
        }
        val config = Shizuku.UserServiceArgs(ComponentName(context, GameScreenService::class.java))
            .daemon(false).processNameSuffix("game_screen").version(27)
        args = config
        connection = link
        var success = false
        try {
            Shizuku.bindUserService(config, link)
            if (!bound.await(12, TimeUnit.SECONDS)) return false
            val session = service ?: return false
            val source = ImageReader.newInstance(1280, 720, PixelFormat.RGBA_8888, 4)
            synchronized(lock) { reader = source }
            source.setOnImageAvailableListener({ stream ->
                synchronized(lock) {
                    if (stream === reader) {
                        val frame = runCatching { stream.acquireLatestImage() }.getOrNull()
                        if (frame != null) { latest?.close(); latest = frame }
                    }
                }
            }, worker)
            val created = session.open(source.surface, name)
            if (created <= 0) return false
            game = name
            id = created
            success = true
            return true
        } catch (_: Exception) { return false }
        finally { if (!success) close() }
    }

    fun launch(name: String) = active && name == game && runCatching { service?.launch() == true }.getOrDefault(false)

    fun foreground(hands: HandsService): String {
        if (!active) return ""
        return try {
            val windows = hands.windowsOnAllDisplays.get(id) ?: return ""
            val top = windows.filter { it.type != AccessibilityWindowInfo.TYPE_ACCESSIBILITY_OVERLAY }
                .maxByOrNull { it.layer } ?: return ""
            if (top.type == AccessibilityWindowInfo.TYPE_APPLICATION && top.root?.packageName?.toString() == game)
                game else ""
        } catch (_: Exception) { "" }
    }

    fun hasFrame() = synchronized(lock) { latest != null && active }

    fun frame(): Bitmap? = synchronized(lock) {
        val image = latest ?: return null
        val plane = image.planes.firstOrNull() ?: return null
        if (!active || plane.pixelStride != 4 || plane.rowStride < 1280*4) return null
        val src = plane.buffer.duplicate()
        val packed = java.nio.ByteBuffer.allocate(1280*720*4)
        for (row in 0 until 720) {
            val start = row * plane.rowStride
            src.limit(start+1280*4).position(start)
            packed.put(src)
        }
        packed.rewind()
        Bitmap.createBitmap(1280,720,Bitmap.Config.ARGB_8888).apply { copyPixelsFromBuffer(packed) }
    }

    @Synchronized fun close() {
        val config = args
        val link = connection
        connection = null
        runCatching { service?.close() }
        service = null
        if (config != null && link != null) runCatching { Shizuku.unbindUserService(config, link, true) }
        args = null
        synchronized(lock) {
            reader?.setOnImageAvailableListener(null, null)
            latest?.close()
            latest = null
            reader?.close()
            reader = null
        }
        game = ""
        id = Display.DEFAULT_DISPLAY
    }
}
