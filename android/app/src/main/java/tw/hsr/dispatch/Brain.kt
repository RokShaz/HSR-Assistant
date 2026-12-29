package tw.hsr.dispatch

import android.content.Context
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File
import java.util.zip.ZipInputStream

/** 把隨附的資料放到手機的私人資料夾，再啟動 Python 的控制台。 */
object Brain {
    private var address: String? = null

    @Synchronized
    fun start(context: Context): String {
        address?.let { return it }
        val root = File(context.filesDir, "root")
        unpack(context, root)
        System.loadLibrary("c++_shared")   // numpy 和辨識元件要用，先載進來
        if (!Python.isStarted()) Python.start(AndroidPlatform(context))
        val url = Python.getInstance().getModule("phone").callAttr("start", Bridge(context), root.path).toString()
        address = url
        return url
    }

    /** 上次跑到一半就斷掉了嗎：工作開始時會留一個記號，正常結束才拿掉。 */
    fun unfinished(context: Context) = File(context.filesDir, "root/userdata/going.json").isFile

    private fun unpack(context: Context, root: File) {
        val info = context.packageManager.getPackageInfo(context.packageName, 0)
        val stamp = "${info.longVersionCode}-${info.lastUpdateTime}"
        val mark = File(root, ".stamp")
        if (mark.isFile && mark.readText() == stamp) return
        for (old in listOf("web", "data", "ocr")) File(root, old).deleteRecursively()
        ZipInputStream(context.assets.open("payload.zip").buffered()).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                val file = File(root, entry.name).canonicalFile
                require(file.path.startsWith(root.canonicalPath + File.separator))
                if (entry.isDirectory) file.mkdirs() else {
                    file.parentFile!!.mkdirs()
                    file.outputStream().use { zip.copyTo(it, 1 shl 16) }
                }
            }
        }
        File(root, "update.apk").delete()
        mark.writeText(stamp)
    }
}
