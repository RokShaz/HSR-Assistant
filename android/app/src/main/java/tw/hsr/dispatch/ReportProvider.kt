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

/** 只提供 reports 資料夾裡的紀錄檔，而且只有分享時被授權的程式讀得到。 */
class ReportProvider : ContentProvider() {
    private fun file(uri: Uri): File {
        val folder = File(context!!.filesDir, "root/reports").canonicalFile
        val file = File(folder, uri.lastPathSegment ?: "").canonicalFile
        if (file.parentFile != folder || !file.isFile) throw FileNotFoundException()
        return file
    }

    override fun onCreate() = true
    override fun getType(uri: Uri) = "application/zip"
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
