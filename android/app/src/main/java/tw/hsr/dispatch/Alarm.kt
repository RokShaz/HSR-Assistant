package tw.hsr.dispatch

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.PowerManager
import android.util.Log
import com.chaquo.python.Python
import java.util.Calendar
import kotlin.concurrent.thread

/** 定時開跑的鬧鐘。時間存在手機裡；手機重開機、App 更新之後鬧鐘會不見，無障礙功能一連上就重新排。 */
class Alarm : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext
        arm(app)                              // 先排好明天的
        saved(app).edit().putLong("rang", System.currentTimeMillis()).putInt("tries", 0).commit()
        ring(app)
    }

    companion object {
        private const val LATE = 30 * 60_000L          // 鬧鐘響過多久還算數

        private fun saved(context: Context) = context.getSharedPreferences("alarm", Context.MODE_PRIVATE)

        /**
         * 叫醒 Python，由它決定要不要開始。App 還沒開的話要載入一陣子，廣播等太久系統會把 App 關掉，所以不等；
         * 無障礙功能連著，App 不會因此被收掉，但這段時間手機不能睡著。
         */
        private fun ring(app: Context) {
            val lock = app.getSystemService(PowerManager::class.java)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "hsr:alarm").apply { acquire(5 * 60_000L) }
            thread {
                try {
                    Brain.start(app)
                    Python.getInstance().getModule("phone").callAttr("due")      // 馬上就會回來
                    saved(app).edit().remove("rang").apply()
                } catch (error: Throwable) {
                    Log.w("Alarm", error)
                } finally {
                    if (lock.isHeld) lock.release()
                }
            }
        }

        /** 無障礙功能（重新）連上：把鬧鐘排回去。鬧鐘響了、還沒開始 App 就被系統關掉的話，再叫一次，最多兩次。 */
        fun back(context: Context) {
            arm(context)
            val book = saved(context)
            val tries = book.getInt("tries", 0)
            if (System.currentTimeMillis() - book.getLong("rang", 0L) > LATE || tries >= 2) return
            book.edit().putInt("tries", tries + 1).commit()
            ring(context.applicationContext)
        }

        /** clock 是 HH:MM，空的就是取消。 */
        fun set(context: Context, clock: String) {
            saved(context).edit().putString("clock", clock).apply()
            arm(context)
        }

        fun arm(context: Context) {
            val manager = context.getSystemService(AlarmManager::class.java)
            val ring = PendingIntent.getBroadcast(context, 1, Intent(context, Alarm::class.java),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
            manager.cancel(ring)
            val clock = (saved(context).getString("clock", "") ?: "").split(":").mapNotNull { it.toIntOrNull() }
            if (clock.size != 2) return
            val at = Calendar.getInstance().apply {
                set(Calendar.HOUR_OF_DAY, clock[0])
                set(Calendar.MINUTE, clock[1])
                set(Calendar.SECOND, 0)
                set(Calendar.MILLISECOND, 0)
                if (timeInMillis <= System.currentTimeMillis()) add(Calendar.DAY_OF_YEAR, 1)
            }.timeInMillis
            // 沒有準時鬧鐘的權限時，系統可能會晚個十幾分鐘
            if (Build.VERSION.SDK_INT < 31 || manager.canScheduleExactAlarms())
                manager.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, ring)
            else manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, ring)
        }
    }
}
