package tw.hsr.dispatch

import android.app.ActivityManager
import android.content.Context
import android.hardware.input.InputManager
import android.os.SystemClock
import android.view.InputDevice
import android.view.InputEvent
import android.view.MotionEvent

/** Runs only inside the ADB Shizuku service. The caller cannot supply the display or UID. */
internal class GameInput(context: Context, private val screen: android.view.Display, private val game: String) {
    private val manager = context.getSystemService(InputManager::class.java)
    private val tasks = context.getSystemService(ActivityManager::class.java)
    private val uid = context.packageManager.getPackageUid(game, 0)
    private val display = screen.displayId.also { require(it > 0) }
    private val taskType = ActivityManager.RunningTaskInfo::class.java
    private val displayField = taskType.getField("displayId")
    private val visibleField = runCatching { taskType.getField("isVisible") }.getOrNull()
    private val setDisplay = MotionEvent::class.java.getMethod("setDisplayId", Integer.TYPE)
    private val getDisplay = MotionEvent::class.java.getMethod("getDisplayId")
    private val inject = InputManager::class.java.getMethod("injectInputEvent", InputEvent::class.java, Integer.TYPE)
    private val targeted = runCatching {
        InputManager::class.java.getMethod("injectInputEvent", InputEvent::class.java, Integer.TYPE, Integer.TYPE)
    }.getOrNull()
    private val gate = Any()
    @Volatile private var enabled = false
    @Volatile private var epoch = 0L
    private var down = 0L
    private var stick: MotionEvent.PointerCoords? = null
    private var finger: MotionEvent.PointerCoords? = null

    @Suppress("DEPRECATION")
    fun visible(): Boolean = runCatching {
        if (!screen.isValid) return false
        val top = tasks.getRunningTasks(64).firstOrNull { displayField.getInt(it) == display } ?: return false
        top.topActivity?.packageName == game && (visibleField?.getBoolean(top) ?: true)
    }.getOrDefault(false)

    private fun point(x: Float, y: Float) = MotionEvent.PointerCoords().apply {
        this.x = x
        this.y = y
        pressure = 1f
        size = 0.05f
    }

    private fun emit(action: Int): Boolean {
        if (!screen.isValid || (action != MotionEvent.ACTION_CANCEL && (!enabled || !visible()))) return false
        val coords = listOfNotNull(stick, finger).toTypedArray()
        if (coords.isEmpty()) return false
        val props = Array(coords.size) { n -> MotionEvent.PointerProperties().apply {
            id = if (stick == null) 1 else n
            toolType = MotionEvent.TOOL_TYPE_FINGER
        } }
        val now = SystemClock.uptimeMillis()
        if (action == MotionEvent.ACTION_DOWN) down = now
        val event = MotionEvent.obtain(down, now, action, coords.size, props, coords,
            0, 0, 1f, 1f, 0, 0, InputDevice.SOURCE_TOUCHSCREEN, 0)
        return try {
            setDisplay.invoke(event, display)
            if (getDisplay.invoke(event) != display) return false
            if (targeted != null) targeted.invoke(manager, event, 1, uid) == true
            else inject.invoke(manager, event, 1) == true
        } catch (_: Exception) { false } finally { event.recycle() }
    }

    private fun reset(): Boolean {
        if (stick != null || finger != null) runCatching { emit(MotionEvent.ACTION_CANCEL) }
        stick = null
        finger = null
        return false
    }

    fun begin(): Boolean = synchronized(gate) {
        reset()
        epoch++
        enabled = visible()
        enabled
    }

    fun cancel() {
        enabled = false
        synchronized(gate) { epoch++; reset() }
    }

    private fun valid(p: FloatArray) = p.size in 2..128 && p.size % 2 == 0 &&
        p.indices.all { i -> p[i].isFinite() && p[i] >= 0f && p[i] < (if (i % 2 == 0) 1280f else 720f) }

    fun steer(p: FloatArray): Boolean = synchronized(gate) {
        if (!enabled || finger != null) return false
        if (p.isEmpty()) {
            val ok = stick == null || emit(MotionEvent.ACTION_UP)
            if (!ok) return reset()
            stick = null
            return true
        }
        if (p.size != 4 || !valid(p)) return reset()
        if (stick == null) {
            stick = point(p[0], p[1])
            if (!emit(MotionEvent.ACTION_DOWN)) return reset()
        }
        stick = point(p[2], p[3])
        emit(MotionEvent.ACTION_MOVE) || reset()
    }

    fun touch(p: FloatArray, time: Int, hold: Int): Boolean = synchronized(gate) {
        if (!enabled || !valid(p) || time !in 0..8000 || hold !in 0..2000) return false
        val turn = epoch
        finger = point(p[0], p[1])
        val second = 1 shl MotionEvent.ACTION_POINTER_INDEX_SHIFT
        if (!emit(if (stick == null) MotionEvent.ACTION_DOWN else MotionEvent.ACTION_POINTER_DOWN or second))
            return reset()
        val duration = time.coerceAtLeast(20)
        val start = SystemClock.uptimeMillis()
        val last = p.size / 2 - 1
        var moved = false
        while (true) {
            if (!enabled || turn != epoch) return reset()
            val dt = SystemClock.uptimeMillis() - start
            if (last > 0 && !moved) {
                val pos = last * dt.coerceAtMost(duration.toLong()).toFloat() / duration
                val i = pos.toInt().coerceAtMost(last - 1)
                fun value(axis: Int): Float {
                    val a = i * 2 + axis
                    return p[a] + (p[a+2] - p[a]) * (pos-i)
                }
                finger = point(value(0), value(1))
                if (!emit(MotionEvent.ACTION_MOVE)) return reset()
                moved = dt >= duration
            }
            if (dt >= duration + hold) break
            SystemClock.sleep(minOf(16L, duration + hold - dt))
        }
        if (!emit(if (stick == null) MotionEvent.ACTION_UP else MotionEvent.ACTION_POINTER_UP or second))
            return reset()
        finger = null
        true
    }
}
