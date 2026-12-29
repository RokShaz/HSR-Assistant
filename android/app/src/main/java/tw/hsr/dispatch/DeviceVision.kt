package tw.hsr.dispatch

import android.app.ActivityManager
import android.content.Context
import android.util.Base64
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.atomic.AtomicInteger

internal object DeviceVision {
    private external fun read(folder: ByteArray, prompt: ByteArray, pixels: ByteArray,
                              w: Int, h: Int): ByteArray?
    private external fun cancel()
    private val epoch = AtomicInteger()
    @Volatile private var loaded = false
    private val verified = mutableSetOf<String>()

    fun stop() {
        epoch.incrementAndGet()
        if (loaded) try { cancel() } catch (_: LinkageError) {}
    }

    private fun prepare(context: Context, root: File, name: String, size: Long, hash: String, id: Int) {
        val target = File(root, name)
        if (target.length() == size && name in verified) return
        val digest = MessageDigest.getInstance("SHA-256")
        val buffer = ByteArray(512 * 1024)
        val temp = File(root, "$name.tmp")
        fun transfer(source: java.io.InputStream, out: java.io.OutputStream?) {
            while (true) {
                check(epoch.get() == id)
                val n = source.read(buffer)
                if (n < 0) break
                digest.update(buffer, 0, n)
                out?.write(buffer, 0, n)
            }
        }
        fun valid() = digest.digest().joinToString("") { "%02x".format(it) } == hash
        if (target.length() == size) {
            target.inputStream().use { transfer(it, null) }
            if (valid()) {
                verified.add(name)
                return
            }
        }
        try {
            check(root.usableSpace > size + 128L * 1024 * 1024)
            context.assets.open("vision/$name").use { input ->
                temp.outputStream().use { transfer(input, it) }
            }
            check(temp.length() == size && valid() && temp.renameTo(target))
            verified.add(name)
        } finally { temp.delete() }
    }

    @Synchronized
    fun predict(context: Context, prompt: String, rgb: String, w: Int, h: Int): String {
        val id = epoch.get()
        return try {
            require(w in 32..1280 && h in 32..1280 && rgb.length <= 4*w*h + 4)
            val memory = ActivityManager.MemoryInfo()
            context.getSystemService(ActivityManager::class.java).getMemoryInfo(memory)
            if (memory.lowMemory || memory.availMem - memory.threshold < 2600000000L) return "{}"
            if (!loaded) {
                System.loadLibrary("hsrvision")
                loaded = true
            }
            val dir = File(context.noBackupFilesDir, "qwen3vl-bd2179e3")
            check(dir.isDirectory || dir.mkdirs())
            prepare(context, dir, "vision.gguf", 1108016576L,
                "bd2179e37645d5435e0214e5399e5997408a7e9685ba527cbb60726e6a32fd99", id)
            prepare(context, dir, "projection.gguf", 822540352L,
                "4dc7bc5863d7fc3ad784acf677f72f009ab5fd3758855f1996b678b621817190", id)
            check(epoch.get() == id)
            val result = read(dir.path.toByteArray(), prompt.toByteArray(),
                Base64.decode(rgb, Base64.NO_WRAP), w, h)
            if (epoch.get() == id) result?.decodeToString() ?: "{}" else "{}"
        } catch (_: Exception) { "{}" }
          catch (_: LinkageError) { "{}" }
          catch (_: OutOfMemoryError) { "{}" }
    }
}
