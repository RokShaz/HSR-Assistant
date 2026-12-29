## 星鐵調度台 4.9 Beta 8

**雙端新增程式內更新**。舊版本請手動安裝一次。之後 Windows 在「版本更新」、Android 在「設定 → 下載與更新」內查詢、下載並驗證新版。安裝前請停止任務，手機請先關閉虛擬螢幕。

**Android 改為只使用 Shizuku 操作遊戲**，已移除無障礙服務與前景觸控。請使用 [Shizuku 13 或更新版](https://shizuku.rikka.app/zh-hant/guide/setup/) 的 ADB 模式。

1. 先退出遊戲。在調度台「設定 → 執行方式」授權並建立虛擬螢幕。
2. 在虛擬螢幕開啟遊戲，查看快照，回總覽測試單項任務與停止。
3. 排程需要保持服務連線及遊戲畫面可用。若黑畫面、手勢無效或遊戲出現在主螢幕，請停止並關閉虛擬螢幕。尚未完成實機遊戲驗證。

**Windows** 保留 MFAAvalonia 總覽。完整解壓 `HSR-Auto-Windows-x64.zip` 後，雙擊最外層的 `start.bat`。

**Android 11 以上 arm64 手機**下載 `HSR-Auto-Android-arm64.apk`。新版使用固定簽章的 `tw.hsr.dispatch` 套件。與舊測試版分開安裝，請保留舊資料，重新授權 Shizuku。之後的更新由 Android 系統確認安裝。

兩份檔案的 SHA-256 列於 `SHA256SUMS.txt`，原始碼提交見 `commit.txt`。MirrorChyan 尚未啟用。

[介面與操作說明](https://github.com/RokShaz/HSR-Assistant/tree/v4.9.0-beta.8#第一次使用) · [MFAAvalonia 授權與對應原始碼](https://github.com/RokShaz/HSR-Assistant/blob/v4.9.0-beta.8/licenses/windows.md) · [回報問題](https://github.com/RokShaz/HSR-Assistant/issues)
