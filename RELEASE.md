## 星鐵調度台 4.9 Beta 9

本次加入 [Lumine 2 整合](https://github.com/RokShaz/HSR-Assistant/pull/1)，讓任務卡關求助與活動操作使用本機模型。現有日常、養成與離線解謎流程保留。

### Windows x64

- 下載並完整解壓 `HSR-Auto-Windows-x64.zip`，雙擊根目錄的 `start.bat`。
- 新安裝及沿用原始 AI 預設值的使用者預設啟用 Lumine 2，保留已自訂的模型設定。服務未就緒時，當輪繼續使用本機流程。
- 模型權重與 GPU 環境需另行安裝。請依[安裝說明](https://github.com/RokShaz/HSR-Assistant/blob/v4.9.0-beta.9/docs/lumine2.md)使用 `desktop/Install-Lumine2.ps1`。安裝後重新開啟調度台可自動啟動服務。

### Android 11 以上 arm64

- 下載 `HSR-Auto-Android-arm64.apk`。沿用固定簽章、Shizuku 與虛擬螢幕。安裝更新前請停止任務並關閉虛擬螢幕。
- Lumine 2 需手動啟用。電腦啟動模型後，用 `adb reverse tcp:8000 tcp:8000` 轉送連線，手機在「請 AI 看畫面」填入設定、儲存並測試。

### 測試範圍

支援 Instant 與 Adaptive Thinking、六段移動、水平轉向、選單游標及點擊檢查。使用模型時會傳送遊戲截圖與目標至指定的本機服務。請使用專用服務並留意付款、條款或資源提示。模型實際遊玩與裝置相容性尚待實機驗證。

`SHA256SUMS.txt` 提供兩個安裝檔的 SHA-256，`commit.txt` 記錄對應原始碼提交。
