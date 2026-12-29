package tw.hsr.dispatch

import android.content.ContentProvider
import android.content.ContentValues
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import java.io.File
import java.io.FileNotFoundException

/** 僅分享經授權的紀錄或已驗證的更新 APK。 */
class ReportProvider : ContentProvider() {
    private fun file(uri: Uri): File {
        if (uri.path == "/installer/update.apk") {
            val root = File(context!!.filesDir, "root").canonicalFile
            val update = File(root, "update.apk")
            if (update.isFile && update.canonicalFile == update) return update
            throw FileNotFoundException()
        }
        val folder = File(context!!.filesDir, "root/reports").canonicalFile
        val file = File(folder, uri.lastPathSegment ?: "").canonicalFile
        if (file.parentFile != folder || !file.isFile) throw FileNotFoundException()
        return file
    }

    override fun onCreate() = true
    override fun getType(uri: Uri) = if (uri.path == "/installer/update.apk")
        "application/vnd.android.package-archive" else "application/zip"
    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor =
        ParcelFileDescriptor.open(file(uri), ParcelFileDescriptor.MODE_READ_ONLY)

    override fun query(uri: Uri, columns: Array<String>?, where: String?, args: Array<String>?, order: String?): Cursor {
        val file = file(uri)
        return MatrixCursor(arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE)).apply { addRow(arrayOf<Any>(file.name, file.length())) }
    }

    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun delete(uri: Uri, where: String?, args: Array<String>?) = 0
    override fun update(uri: Uri, values: ContentValues?, where: String?, args: Array<String>?) = 0
}
