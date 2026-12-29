package tw.hsr.dispatch

import android.content.Context
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.os.Binder
import android.os.Process
import android.view.Surface
import java.util.concurrent.TimeUnit
import kotlin.system.exitProcess

/** Shizuku v13 ADB user service. No command strings or display IDs from clients. */
class GameScreenService(private val client: Context) : IGameScreen.Stub() {
    private var screen: VirtualDisplay? = null
    private var target = ""
    private val games = setOf("com.HoYoverse.hkrpgoversea", "com.miHoYo.hkrpg",
        "com.miHoYo.hkrpg.bilibili", "com.miHoYo.cloudgames.hkrpg")

    private fun verify() {
        check(Process.myUid() == 2000 && Binder.getCallingUid() == client.applicationInfo.uid)
    }

    @Synchronized override fun open(surface: Surface, game: String): Int {
        try {
            verify()
            require(game in games && surface.isValid && screen == null)
            val caller = Binder.clearCallingIdentity()
            try {
                val shell = client.createPackageContext("com.android.shell", 0)
                check(shell.applicationInfo.uid == Process.myUid())
                val manager = shell.getSystemService(DisplayManager::class.java)
                val flags = DisplayManager.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY or
                    DisplayManager.VIRTUAL_DISPLAY_FLAG_PUBLIC
                val created = manager.createVirtualDisplay("HSR game", 1280, 720, 240, surface, flags)
                    ?: return -1
                screen = created
                target = game
                return created.display.displayId
            } finally { Binder.restoreCallingIdentity(caller) }
        } finally { surface.release() }
    }

    @Synchronized override fun launch(): Boolean {
        verify()
        val display = screen?.display ?: return false
        if (!display.isValid || display.displayId <= 0 || target !in games) return false
        val process = ProcessBuilder("/system/bin/am", "start", "--display", display.displayId.toString(),
            "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER", "-p", target)
            .redirectErrorStream(true).start()
        return try {
            process.waitFor(8, TimeUnit.SECONDS) && process.exitValue() == 0 &&
                !process.inputStream.bufferedReader().use { it.readText() }.contains("Error:")
        } finally { process.destroy() }
    }

    @Synchronized override fun close() {
        verify()
        screen?.release()
        screen = null
        target = ""
    }

    @Synchronized override fun destroy() {
        screen?.release()
        exitProcess(0)
    }
}
