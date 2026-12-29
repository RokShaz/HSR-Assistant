package tw.hsr.dispatch

import android.content.ContentProvider
import android.content.ContentValues
import android.content.pm.PackageManager
import android.database.Cursor
import android.net.Uri
import android.os.Binder
import android.os.Bundle
import android.os.Process
import android.util.Base64

/** Local-only inference for emulators which translate ARM64 Python. */
class VisionProvider : ContentProvider() {
    override fun onCreate() = true

    override fun call(method: String, arg: String?, extras: Bundle?): Bundle? {
        val app = context ?: return null
        val uid = Binder.getCallingUid()
        if (app.packageManager.checkSignatures(uid, Process.myUid()) != PackageManager.SIGNATURE_MATCH ||
            callingPackage !in setOf("tw.hsr.dispatch.puzzlelab", "tw.hsr.dispatch.debug")) return null
        if (method == "cancel") {
            DeviceVision.stop()
            return null
        }
        if (method != "read" || arg == null || arg.length > 12000 || extras == null) return null
        val w = extras.getInt("w")
        val h = extras.getInt("h")
        val rgb = extras.getByteArray("rgb") ?: return null
        if (w !in 32..736 || h !in 32..736 || rgb.size != w*h*3 || rgb.size > 950000) return null
        val token = Binder.clearCallingIdentity()
        try {
            val result = DeviceVision.predict(app, arg, Base64.encodeToString(rgb, Base64.NO_WRAP), w, h)
            return Bundle().apply { putString("result", result) }
        } finally { Binder.restoreCallingIdentity(token) }
    }

    override fun getType(uri: Uri): String? = null
    override fun query(uri: Uri, projection: Array<out String>?, selection: String?,
                       selectionArgs: Array<out String>?, sortOrder: String?): Cursor? = null
    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun update(uri: Uri, values: ContentValues?, selection: String?, selectionArgs: Array<out String>?) = 0
    override fun delete(uri: Uri, selection: String?, selectionArgs: Array<out String>?) = 0
}
