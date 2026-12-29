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
    @Volatile private var input: GameInput? = null
    private var target = ""
    private val games = setOf("com.HoYoverse.hkrpgoversea", "com.miHoYo.hkrpg",
        "com.miHoYo.hkrpg.bilibili", "com.miHoYo.cloudgames.hkrpg")

    private fun verify() {
        check(Process.myUid() == 2000 && Binder.getCallingUid() == client.applicationInfo.uid)
    }

    @Synchronized override fun open(surface: Surface, game: String, owner: android.os.IBinder): Int {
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
                owner.linkToDeath({ destroy() }, 0)
                input = GameInput(shell, created.display, game)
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

    private inline fun <T> asOwner(block: () -> T): T {
        verify()
        val caller = Binder.clearCallingIdentity()
        return try { block() } finally { Binder.restoreCallingIdentity(caller) }
    }

    override fun visible() = asOwner { input?.visible() == true }
    override fun begin() = asOwner { input?.begin() == true }
    override fun touch(points: FloatArray, time: Int, hold: Int) =
        asOwner { input?.touch(points, time, hold) == true }
    override fun steer(points: FloatArray) = asOwner { input?.steer(points) == true }
    override fun cancel() { asOwner { input?.cancel() } }

    @Synchronized override fun close() {
        verify()
        input?.cancel()
        input = null
        screen?.release()
        screen = null
        target = ""
    }

    @Synchronized override fun destroy() {
        input?.cancel()
        input = null
        screen?.release()
        exitProcess(0)
    }
}
