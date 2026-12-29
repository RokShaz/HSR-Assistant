package tw.hsr.dispatch

import android.app.Activity
import android.app.ActivityManager
import android.os.Bundle
import android.util.Log
import android.widget.TextView
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform

/** Isolated debug-only APK. No network, accessibility or account access. */
class LabActivity : Activity() {
    private lateinit var screen: TextView
    private fun report(text: String) {
        Log.i("PuzzleLab", text)
        runOnUiThread { screen.append(text + "\n") }
    }
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        screen = TextView(this).apply { textSize = 16f; setPadding(24,24,24,24) }
        setContentView(screen)
        Thread {
            try {
                val info = ActivityManager.MemoryInfo()
                getSystemService(ActivityManager::class.java).getMemoryInfo(info)
                report("Android ${android.os.Build.VERSION.SDK_INT} free ${info.availMem / 1000000} MB")
                if (!Python.isStarted()) Python.start(AndroidPlatform(applicationContext))
                val lab = Python.getInstance().getModule("puzzlebench")
                for (key in listOf("horizontal", "vertical", "ring", "layers")) {
                    report(lab.callAttr("measure", key).toString())
                }
                System.loadLibrary("hsrvision")
                report("JNI loaded")
                for (flip in listOf(false, true)) {
                    report(lab.callAttr("vision", Bridge(applicationContext), flip).toString())
                }
                report("Finished")
            } catch (t: Throwable) {
                Log.e("PuzzleLab", "Failed", t)
                report(t.toString().take(400))
            }
        }.start()
    }
    override fun onDestroy() {
        DeviceVision.stop()
        super.onDestroy()
    }
}
