package tw.hsr.dispatch

import android.app.Application
import android.util.Log
import java.io.File

/** 沒接到的錯誤先寫進檔案再讓系統關掉 App，下次打開才說得出為什麼。 */
class App : Application() {
    override fun onCreate() {
        super.onCreate()
        val usual = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, error ->
            try {
                val folder = File(filesDir, "root/userdata").apply { mkdirs() }
                File(folder, "crash.txt").writeText("${System.currentTimeMillis()}\n${thread.name}\n${Log.getStackTraceString(error)}")
            } catch (_: Throwable) {      // 連寫檔都不行就算了
            }
            usual?.uncaughtException(thread, error)
        }
    }
}
