# 在星鐵調度台使用 Lumine 2

Windows 新安裝與沿用 4.9 原始 AI 預設值的設定會自動選用 Lumine 2。已選其他模型或已關閉 Lumine 2 的設定會保留。Android 需手動開啟。各端的任務、組隊、養成、對話與戰鬥仍由現有流程負責。當任務求助或活動代打呼叫 Agent 時，Lumine 2 才會接手。辨認出的機關先交給離線解法。

## Windows 首次安裝

1. 準備 Git、uv、支援的 NVIDIA GPU 與驅動。核對[上游安裝指南](https://github.com/LumineResearch/Lumine2/blob/0faaf2ad8dc688fd5b193726e64d4433900103c0/server/docs/INSTALL.zh-CN.md#native-windows)。下載[官方權重](https://huggingface.co/LumineResearch/Lumine2)至獨立目錄，例如 D:\Models\Lumine2。整合包不含權重或 CUDA 執行環境。
2. 在調度台根目錄開啟 PowerShell，執行下列指令。安裝程式會在本機使用者目錄下載固定版本的上游原始碼、安裝專用環境並執行上游 GPU 測試。請預留下載時間和磁碟空間。

```powershell
.\desktop\Install-Lumine2.ps1 -ModelPath 'D:\Models\Lumine2'
```

3. 重新啟動 Windows 整合包的 start.bat。偵測到上述安裝且連接埠空閒時會另開模型視窗。等候預熱，在詳細控制台的「請 AI 看畫面」按「測試」。這只讀取健康狀態。服務未就緒時當輪使用原有本機流程，下次任務再試。若已自行啟動服務，只要用同一連接埠即可。結束時關閉模型視窗釋放顯存。
4. 先用一個可中止的支線測試。檢查執行紀錄有沒有 Lumine 2 連線和動作。需停止時按調度台的「停止目前任務」。如想停用，關閉 AI 協助開關。避免讓兩套控制器同時操作遊戲。

## Android 和遠端 GPU

在已授權的裝置上，電腦執行 `adb reverse tcp:8000 tcp:8000`，讓手機的本機連接埠轉至 PC。手機點「填入 Lumine 2 設定」、儲存、測試並開啟 AI 協助。中斷時執行 `adb reverse --remove tcp:8000`。這只轉送推理請求，手機仍使用原有 Shizuku 虛擬螢幕。遠端 GPU 可透過 SSH 本機轉送連至伺服器的 127.0.0.1:8000。請勿公開未驗證的服務。

## 範圍與限制

- 每個控制器需獨占一個服務。切換目標會呼叫 /reset 清掉該服務之前的記憶。每一步傳送含遊戲 HUD 的 PNG 截圖、目標與提示。模型服務可能看到 UID。請只連至自己信任的服務。調度台不傳送既有雲端 API 金鑰給 Lumine 2。
- 依 /health 選用 Instant 或 Adaptive Thinking。效能取決於 OCR、推理和連線，沒有保證每秒五幀。畫面過暗、付款或條款提示、失焦、動作異常時會攔截或交回原流程。辨識有誤判可能，請有人值守並遵守遊戲條款。
- 僅支援移動、水平轉向、選單虛擬游標、單擊與返回等受限動作。使用遊戲內已有的點擊檢查。沒有直接注入任意系統鍵鼠指令。這不代表已驗證全劇情、全成就或所有關卡。
- 可在專案根目錄執行 `python -B -m unittest discover -s tests -p test_lumine.py -v`。模擬服務測試不需要 GPU。上游模型與服務使用 [Apache-2.0](https://github.com/LumineResearch/Lumine2/blob/0faaf2ad8dc688fd5b193726e64d4433900103c0/LICENSE)，由安裝程式獨立取得。
