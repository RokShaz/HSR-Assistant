package tw.hsr.dispatch

import android.annotation.SuppressLint
import android.app.Activity
import android.app.KeyguardManager
import android.os.Bundle
import android.view.Gravity
import android.widget.TextView

/** 定時開跑時把螢幕叫醒。手機沒有設密碼就直接解開；有設的話系統會請玩家解鎖，程式不會、也不能代替。 */
class WakeActivity : Activity() {
    private lateinit var page: TextView
    private var asked = false

    @SuppressLint("SetTextI18n")
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        setShowWhenLocked(true)
        setTurnScreenOn(true)
        page = TextView(this).apply {
            text = "到了定時開跑的時間，解鎖手機就會開始。\n\n點一下畫面來解鎖。今天不想跑的話，不用理它。"
            textSize = 18f
            gravity = Gravity.CENTER
            setTextColor(getColor(R.color.sign))
            setBackgroundColor(getColor(R.color.ground))
            setPadding(48, 48, 48, 48)
            setOnClickListener { unlock() }
        }
        setContentView(page)
    }

    /** 畫面真的出現之後才能請系統解鎖，太早會被取消。自動問一次就好，玩家按了返回就不要一直跳出來。 */
    override fun onResume() {
        super.onResume()
        if (!asked) page.postDelayed({ unlock() }, 400)
        asked = true
    }

    private fun unlock() {
        if (isFinishing) return
        getSystemService(KeyguardManager::class.java).requestDismissKeyguard(this, object : KeyguardManager.KeyguardDismissCallback() {
            override fun onDismissSucceeded() = finish()
            override fun onDismissError() = finish()          // 本來就沒有鎖
        })
    }
}
