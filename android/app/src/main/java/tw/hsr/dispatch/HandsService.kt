package tw.hsr.dispatch

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.accessibilityservice.GestureDescription.StrokeDescription
import android.annotation.SuppressLint
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PathMeasure
import android.graphics.PixelFormat
import android.graphics.PointF
import android.graphics.Rect
import android.graphics.drawable.GradientDrawable
import android.media.AudioAttributes
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.os.SystemClock
import android.os.VibrationEffect
import android.os.Vibrator
import android.text.TextUtils
import android.view.Display
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.widget.LinearLayout
import android.widget.TextView
import java.nio.ByteBuffer
import java.util.ArrayDeque
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference
import kotlin.concurrent.thread

/** 手機版的眼睛和手：用系統的無障礙功能截圖、點按、滑動，不需要 Root。 */
class HandsService : AccessibilityService() {

    companion object {
        @Volatile var current: HandsService? = null
        fun idle(): Boolean {
            val service = current ?: return true
            val done = CountDownLatch(1)
            var ok = false
            service.hand.post {
                ok = !service.working && service.moves.isEmpty() && service.held == null && service.target == null
                done.countDown()
            }
            return done.await(2, TimeUnit.SECONDS) && ok
        }
    }

    private val main = Handler(Looper.getMainLooper())
    private val eyes = Executors.newSingleThreadExecutor()
    private lateinit var hand: Handler
    @Volatile private var front = ""
    @Volatile var interrupted = false
    @Volatile var failure = ""

    override fun onServiceConnected() {
        hand = Handler(HandlerThread("hand").apply { start() }.looper)
        current = this
        Alarm.back(this)
        // App 閃退或被系統關掉之後，系統會自己把這個服務叫回來：工作還沒做完的話就接著跑
        if (Brain.unfinished(this)) thread {
            try {
                Brain.start(applicationContext)
            } catch (_: Throwable) {      // 起不來就等玩家自己打開 App，那時畫面上會寫原因
            }
        }
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent) {
        val name = event.packageName?.toString() ?: return
        if (name != packageName && event.className?.startsWith("android.widget") != true) front = name
    }

    override fun onInterrupt() {}

    override fun onUnbind(intent: android.content.Intent?): Boolean {
        current = null
        return super.onUnbind(intent)
    }

    override fun onDestroy() {
        current = null
        super.onDestroy()
    }

    /** 最前面的程式。 */
    fun foreground(): String = try {
        if (GameScreen.selected) GameScreen.foreground(this) else rootInActiveWindow?.packageName?.toString() ?: front
    } catch (_: Exception) {
        if (GameScreen.selected) "" else front
    }

    // ---- 眼睛 ----

    class Frame(val width: Int, val height: Int, val realWidth: Int, val realHeight: Int, val pixels: ByteArray)

    private var small: Bitmap? = null               // 縮小後的圖和像素都重複用同一塊，不要每張都重新配
    private var pixels = ByteArray(0)
    @Volatile private var ticket = 0                // 第幾次截圖；逾時之後才回來的舊圖不要

    /** 截一張圖並縮到指定高度（寬度照比例），像素是 RGBA。下一次截圖會蓋掉同一塊像素，拿到之後要馬上複製走。 */
    @Synchronized
    fun grab(height: Int): Frame? {
        if (GameScreen.selected) {
            failure = "虛擬螢幕沒有可用的遊戲畫面"
            if (GameScreen.foreground(this).isEmpty()) return null
            return GameScreen.frame()?.let { shrink(it, height) }
        }
        repeat(12) {      // 系統限制截圖的間隔（Android 11 是一秒一張），太快就等一下再試
            val box = AtomicReference<Frame?>()
            val wait = CountDownLatch(1)
            val turn = ++ticket
            var retry = false
            takeScreenshot(Display.DEFAULT_DISPLAY, eyes, object : TakeScreenshotCallback {
                override fun onSuccess(shot: ScreenshotResult) {
                    try {
                        shot.hardwareBuffer.use { if (turn == ticket) box.set(shrink(Bitmap.wrapHardwareBuffer(it, shot.colorSpace)!!, height)) }
                    } catch (error: Throwable) {      // 記憶體不夠是 Error 不是 Exception，沒接到的話整個 App 會閃退
                        failure = "處理截圖失敗：$error"
                    }
                    wait.countDown()
                }

                override fun onFailure(code: Int) {
                    failure = "截圖失敗，代碼 $code"
                    retry = code == ERROR_TAKE_SCREENSHOT_INTERVAL_TIME_SHORT
                    wait.countDown()
                }
            })
            if (!wait.await(8, TimeUnit.SECONDS)) failure = "截圖逾時"
            // 系統服務會把上面那個 callback 留著好一陣子，所以裡面不能還抓著圖，不然記憶體會一直長到閃退
            box.getAndSet(null)?.let { return it }
            if (!retry) return null
            Thread.sleep(120)
        }
        return null
    }

    private fun shrink(hard: Bitmap, height: Int): Frame {
        val full = hard.copy(Bitmap.Config.ARGB_8888, false)
        hard.recycle()
        try {
            val width = full.width * height / full.height
            val page = small?.takeIf { it.width == width && it.height == height }
                ?: Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888).also { small?.recycle(); small = it }
            // 有些手機的截圖是廣色域，畫到一般的 sRGB 圖上，顏色數字才會和遊戲原本的一樣
            Canvas(page).drawBitmap(full, null, Rect(0, 0, width, height), Paint(Paint.FILTER_BITMAP_FLAG))
            if (pixels.size != width * height * 4) pixels = ByteArray(width * height * 4)
            page.copyPixelsToBuffer(ByteBuffer.wrap(pixels))
            return Frame(width, height, full.width, full.height, pixels)
        } finally {
            full.recycle()
        }
    }

    // ---- 手 ----

    /** hold：滑到終點後停多久再放開。 */
    private class Move(val path: Path, val time: Long, val hold: Long) {
        val done = CountDownLatch(1)
        @Volatile var ok = false
    }

    private val moves = ArrayDeque<Move>()
    private var held: StrokeDescription? = null
    private var at = PointF()
    private var center = PointF()
    private var target: PointF? = null
    private var working = false
    private var sway = false
    private var broken = 0          // 連續被中斷幾次，太多次就先不重按搖桿
    @Volatile private var accepting = true
    @Volatile private var actionGeneration = 0

    /** 點按或滑動；points 是 x1, y1, x2, y2…，hold 是滑到終點後停幾毫秒再放開。搖桿按著的時候會用另一根手指同時做。 */
    fun touch(points: FloatArray, time: Int, hold: Int): Boolean {
        if (!accepting) return false
        val path = Path().apply {
            moveTo(points[0].coerceAtLeast(0f), points[1].coerceAtLeast(0f))
            for (i in 2 until points.size step 2) lineTo(points[i].coerceAtLeast(0f), points[i + 1].coerceAtLeast(0f))
        }
        val move = Move(path, time.toLong().coerceIn(20, 8000), hold.toLong().coerceIn(0, 2000))
        hand.post {
            if (accepting) {
                moves.add(move)
                pump()
            } else {
                move.done.countDown()
            }
        }
        return move.done.await(time + hold + 6000L, TimeUnit.MILLISECONDS) && move.ok
    }

    /** 搖桿：從 (cx, cy) 按住推到 (x, y)，一直按到 letGo。 */
    fun stick(cx: Float, cy: Float, x: Float, y: Float) {
        if (!accepting) return
        hand.post {
            if (!accepting) return@post
            if (target == null && held == null) center = PointF(cx, cy)
            target = PointF(x, y)
            broken = 0
            pump()
        }
    }

    fun letGo() {
        val wait = CountDownLatch(1)
        hand.post { target = null; pump(); hand.post { wait.countDown() } }
        wait.await(2, TimeUnit.SECONDS)
    }

    /** 停止後不再接受新動作，並讓還在佇列裡的動作立即回報失敗。正在執行的手勢結束後也不會接著重試，只會把還按著的手指放開。 */
    private fun cancelActions() {
        accepting = false
        actionGeneration += 1
        hand.post {
            target = null
            while (moves.isNotEmpty()) {
                moves.removeFirst().done.countDown()
            }
            if (!working) liftFinger()
        }
    }

    /** 搖桿是一筆接一筆按住的：不補上「放開」的最後一筆，系統會讓那根手指一直按著，停止之後角色還會往前跑。這是收尾，不是新的動作。 */
    private fun dispatchGestureToGame(gesture: GestureDescription, callback: GestureResultCallback, handler: Handler): Boolean {
        if (gesture.displayId != GameScreen.displayId) return false
        if (GameScreen.selected && GameScreen.foreground(this).isEmpty()) {
            target = null
            return false
        }
        return try { dispatchGesture(gesture, callback, handler) } catch (_: RuntimeException) { false }
    }

    private fun liftFinger() {
        val before = held ?: return
        held = null
        working = true
        val path = Path().apply { moveTo(at.x, at.y); lineTo(at.x, at.y) }
        val last = GestureDescription.Builder().setDisplayId(GameScreen.displayId).addStroke(before.continueStroke(path, 0, 12, false)).build()
        val sent = dispatchGestureToGame(last, object : GestureResultCallback() {
            override fun onCompleted(gesture: GestureDescription?) = finish(null, true)
            override fun onCancelled(gesture: GestureDescription?) = finish(null, false)
        }, hand)
        if (!sent) finish(null, false)
    }

    /** 一筆畫真正停下來的位置。系統要求下一筆從一模一樣的座標接著畫，自己算會差一點點，所以用同樣的方法量。 */
    private fun endOf(path: Path): PointF {
        val measure = PathMeasure(path, false)
        val spot = FloatArray(2)
        return if (measure.length > 0f && measure.getPosTan(measure.length, spot, null)) PointF(spot[0], spot[1]) else at
    }

    private fun pump() {
        if (!accepting) return
        if (working) return
        val generation = actionGeneration
        val goal = target
        val move = moves.poll()
        if (goal == null && held == null && move == null) return
        if (move != null || held == null) press()          // 這一組手勢會有新的手指按下去
        if (move != null && move.hold > 0 && goal == null && held == null) {
            dragAndHold(move)
            return
        }
        val builder = GestureDescription.Builder().setDisplayId(GameScreen.displayId)
        // 接著按住的那一筆要自己先開始，另一根手指晚一點點才下去，否則系統會整組取消
        val late = if (held != null) 20L else 0L
        val length = maxOf(150L, late + (move?.time ?: 0L) + 10)
        val before = held
        val here = at
        var next: StrokeDescription? = null
        if (goal != null) {
            val path = Path()
            val from = if (before == null) center else at
            path.moveTo(from.x, from.y)
            // 完全不動的一筆系統會當成沒有內容而取消，所以按住時讓手指輕輕晃一個像素
            sway = !sway
            path.lineTo(goal.x + if (sway) 1f else 0f, goal.y)
            next = if (before == null) StrokeDescription(path, 0, length, true) else before.continueStroke(path, 0, length, true)
            at = from
            at = endOf(path)
            builder.addStroke(next)
        } else if (before != null) {
            val path = Path().apply { moveTo(at.x, at.y); lineTo(at.x, at.y) }
            builder.addStroke(before.continueStroke(path, 0, 12, false))
        }
        move?.let { builder.addStroke(StrokeDescription(it.path, late, it.time)) }
        if (!accepting || generation != actionGeneration) {
            at = here                      // 這一筆不送了，手指還停在上一筆的位置，finish 會把它放開
            finish(move, false)
            return
        }
        held = next
        working = true
        val sent = dispatchGestureToGame(builder.build(), object : GestureResultCallback() {
            override fun onCompleted(gesture: GestureDescription?) {
                broken = 0
                finish(move, generation == actionGeneration)
            }

            override fun onCancelled(gesture: GestureDescription?) {
                // 通常是你自己碰了螢幕，或系統把手勢中斷
                interrupted = true
                lost(before != null || next != null, move, generation)
            }
        }, hand)
        if (!sent) {
            failure = "手勢沒有送出"
            lost(before != null || next != null, move, generation)
        }
    }

    /** 滑到終點停一下再放開：放開的瞬間手指是停著的，清單就不會因為慣性多滑一段。 */
    private fun dragAndHold(move: Move) {
        working = true
        val generation = actionGeneration
        val slide = StrokeDescription(move.path, 0, move.time, true)
        at = endOf(move.path)
        send(slide, generation) { arrived ->
            if (!arrived) {
                finish(move, false)
            } else if (!accepting || generation != actionGeneration) {
                held = slide               // 滑到一半按了停止：不用停那一下，直接放開
                finish(move, false)
            } else {
                val rest = Path().apply { moveTo(at.x, at.y); lineTo(at.x + 1f, at.y) }
                send(slide.continueStroke(rest, 0, move.hold, false), generation) { finish(move, it && generation == actionGeneration) }
            }
        }
    }

    private fun send(stroke: StrokeDescription, generation: Int, then: (Boolean) -> Unit) {
        if (!accepting || generation != actionGeneration) {
            then(false)
            return
        }
        val sent = dispatchGestureToGame(GestureDescription.Builder().setDisplayId(GameScreen.displayId).addStroke(stroke).build(), object : GestureResultCallback() {
            override fun onCompleted(gesture: GestureDescription?) = then(true)

            override fun onCancelled(gesture: GestureDescription?) {
                interrupted = true
                then(false)
            }
        }, hand)
        if (!sent) {
            failure = "手勢沒有送出"
            then(false)
        }
    }

    /**
     * 手勢被中斷。玩家的手指碰到螢幕時，系統會先取消這邊的手勢，再把玩家那一下送出去；
     * 這時候馬上再出手，換成玩家那一下被系統取消，按「停止」就會沒反應。所以先等一下，看是不是玩家。
     */
    private fun lost(stick: Boolean, move: Move?, generation: Int) {
        held = null
        if (!accepting || generation != actionGeneration) {
            finish(move, false)
            return
        }
        broken += 1
        if (broken > 3) target = null
        if (!stick) {
            finish(move, false)
            return
        }
        val since = SystemClock.uptimeMillis()
        hand.postDelayed({ recover(since, move, generation) }, 120)
    }

    /** 不是玩家碰的：搖桿可能還卡在按著的狀態，先在搖桿中間輕點一下讓它放開，需要的話再重新按住。是玩家就不碰，讓他操作。 */
    private fun recover(since: Long, move: Move?, generation: Int) {
        val player = touched > maxOf(since - 250, pressed + 60)     // 自己剛按下去的那一下不算
        if (player) {
            person = touched
            target = null
        }
        if (player || !accepting || generation != actionGeneration) {
            finish(move, false)
            return
        }
        press()
        val path = Path().apply { moveTo(center.x, center.y); lineTo(center.x, center.y) }
        val tap = GestureDescription.Builder().setDisplayId(GameScreen.displayId).addStroke(StrokeDescription(path, 0, 20)).build()
        val sent = dispatchGestureToGame(tap, object : GestureResultCallback() {
            override fun onCompleted(gesture: GestureDescription?) = finish(move, false)
            override fun onCancelled(gesture: GestureDescription?) = finish(move, false)
        }, hand)
        if (!sent) finish(move, false)
    }

    private fun finish(move: Move?, ok: Boolean) {
        working = false
        if (pressing) {
            pressing = false
            released = SystemClock.uptimeMillis()
        }
        move?.let { it.ok = ok; it.done.countDown() }
        if (accepting) pump() else liftFinger()
    }

    // ---- 玩家自己在碰螢幕 ----

    @Volatile private var pressed = 0L         // 自己上次有手指按下去、做完的時間（搖桿接著按住的不算）
    @Volatile private var released = 0L
    @Volatile private var pressing = false
    @Volatile private var person = 0L          // 玩家上次碰螢幕的時間
    @Volatile private var touched = 0L         // 上次有手指按下去的時間，不分是誰

    private fun press() {
        pressed = SystemClock.uptimeMillis()
        pressing = true
    }

    /** 螢幕被按下去，系統會通知一聲，但不會說是誰按的：剛好是自己出手的時候就當作自己，其他都是玩家。 */
    private fun felt(time: Long) {
        touched = time
        val mine = time >= pressed - 40 && (pressing || time <= pressed + 400 || time <= released + 80)
        if (!mine) person = time
    }

    /** 玩家上次碰螢幕是幾毫秒前；沒有就是 -1。 */
    fun personAgo(): Long = if (person == 0L) -1L else SystemClock.uptimeMillis() - person

    // ---- 浮在遊戲上的小牌子 ----

    private var sign: View? = null
    private var label: TextView? = null
    private var go: TextView? = null
    private var asked = false
    @Volatile var stopPressed = false
    @Volatile var resumePressed = false

    /** waiting 是等玩家幫忙的時候：字可以長一點，並多一顆「繼續」。 */
    @SuppressLint("SetTextI18n", "ClickableViewAccessibility")
    fun show(text: String, waiting: Boolean) = main.post {
        if (sign == null) {
            val unit = resources.displayMetrics.density
            fun dp(value: Int) = (value * unit).toInt()
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(0, dp(3), dp(4), dp(3))
                background = GradientDrawable().apply { cornerRadius = 11 * unit; setColor(Color.argb(225, 20, 35, 63)) }
            }
            label = TextView(this).apply {
                setTextColor(Color.WHITE); textSize = 11f
                ellipsize = TextUtils.TruncateAt.END
                setPadding(dp(10), dp(3), dp(8), dp(3))
            }
            fun button(name: String, color: Int, press: () -> Unit) = TextView(this).apply {
                this.text = name; textSize = 12f; setTextColor(Color.WHITE)
                setPadding(dp(13), dp(5), dp(13), dp(5))
                background = GradientDrawable().apply { cornerRadius = 9 * unit; setColor(color) }
                setOnClickListener { press() }
            }
            go = button("繼續", Color.rgb(27, 127, 87)) {
                if (sign === row) { resumePressed = true; label?.text = "好，接著跑" }
            }
            val stop = button("停止", Color.rgb(191, 50, 41)) { halt(row) }
            stop.setOnTouchListener { _, event ->
                if (event.actionMasked == MotionEvent.ACTION_DOWN) {
                    felt(event.eventTime)
                    halt(row)
                }
                false
            }
            row.setOnTouchListener { _, event ->
                if (event.actionMasked == MotionEvent.ACTION_OUTSIDE || event.actionMasked == MotionEvent.ACTION_DOWN) felt(event.eventTime)
                false
            }
            row.addView(label)
            row.addView(go)
            row.addView(stop, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(3) })
            val layout = WindowManager.LayoutParams(
                WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS or
                    WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH or      // 玩家自己在操作時要讓開
                    WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON,             // 跑的時候螢幕不要自己關掉
                PixelFormat.TRANSLUCENT
            ).apply { gravity = Gravity.BOTTOM or Gravity.START; x = dp(34); y = dp(2) }   // 避開圓角和鏡頭孔
            getSystemService(WindowManager::class.java).addView(row, layout)
            sign = row
        }
        go?.visibility = if (waiting) View.VISIBLE else View.GONE
        // 平常不能蓋到畫面正中間，對話的「下一句」在那裡
        val wide = getSystemService(WindowManager::class.java).currentWindowMetrics.bounds.width()
        val unit = resources.displayMetrics.density
        label?.maxWidth = (if (waiting) wide * .55f else wide * .47f - 125 * unit).toInt().coerceAtLeast((90 * unit).toInt())
        label?.maxLines = if (waiting) 3 else 1
        label?.text = text
        if (waiting && !asked) buzz()
        asked = waiting
    }

    /** 手指一碰到「停止」就算數，不等放開：走路的時候兩邊的手勢會被系統互相取消，等到放開常常已經不算一次點按。 */
    private fun halt(row: View) {
        if (sign !== row) return             // 按下去就生效了，放開的時候工作可能已經停完、牌子也收了：不要連下一個工作一起停掉
        stopPressed = true
        cancelActions()
        label?.text = "正在停止…"
    }

    /** 要玩家幫忙時震動兩下，手機放在旁邊也會注意到。 */
    @Suppress("DEPRECATION")
    private fun buzz() {
        try {
            val like = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).build()
            getSystemService(Vibrator::class.java).vibrate(VibrationEffect.createWaveform(longArrayOf(0, 220, 160, 220), -1), like)
        } catch (_: Exception) {      // 沒有震動馬達就算了
        }
    }

    fun hide() = main.post {
        sign?.let { getSystemService(WindowManager::class.java).removeView(it) }
        sign = null
        label = null
        go = null
        asked = false
        stopPressed = false
        resumePressed = false
        person = 0L
        accepting = true
    }

    /** 小牌子蓋住的範圍，分析畫面時要略過。 */
    fun signBox(): IntArray? {
        val view = sign ?: return null
        if (view.width == 0) return null
        val spot = IntArray(2)
        view.getLocationOnScreen(spot)
        val box = Rect(spot[0], spot[1], spot[0] + view.width, spot[1] + view.height)
        return intArrayOf(box.left, box.top, box.right, box.bottom)
    }
}
