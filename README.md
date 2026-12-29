# 星鐵調度台 · HSR-Auto

用畫面辨識協助《崩壞：星穹鐵道》的日常、體力、領獎與隊伍養成。Windows 和 Android 可以各自運作。活動、探索、主支線和解謎仍在測試，遇到需要判斷的選項請手動接管。

## 下載 4.9 測試版

| 平台 | 直接下載 | 啟動方式 |
| --- | --- | --- |
| Windows 10／11 x64 | [Windows ZIP](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.2/HSR-Auto-Windows-x64.zip) | 完整解壓後執行 `desktop\start.bat` |
| Android 11 以上 · arm64-v8a | [Android APK](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.2/HSR-Auto-debug.apk) | 直接在手機安裝，不需要電腦或 Termux |
| Windows 選用介面 | [MFAAvalonia 面板 ZIP](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.2/HSR-Auto-MFA.zip) | 另需 MFAAvalonia，請看[面板設定](desktop/mfa/README.md) |

[所有版本](https://github.com/RokShaz/HSR-Assistant/releases) · [SHA-256 校驗檔](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.2/SHA256SUMS.txt) · [建置狀態](https://github.com/RokShaz/HSR-Assistant/actions/workflows/build.yml)

下載後核對 SHA-256。Windows 可執行 `Get-FileHash 檔名`。若檔案不符請停止安裝。每個版本另附 `commit.txt` 方便對照原始碼。MirrorChyan 尚未接入，現階段直接使用 GitHub 免費下載。

## Windows

1. 安裝 [Python 3.13 x64](https://www.python.org/downloads/windows/)，保留 py 啟動器。第一次開啟需要連網安裝相依套件。控制台在瀏覽器開啟後，請保留命令列視窗。
2. 啟動電腦版遊戲，使用預設按鍵。執行需要[三月七小助手](https://github.com/moesnow/March7thAssistant)的任務前，請完成助手設定並使用簡體中文遊戲介面和 1920×1080 視窗。
3. 先以單項任務確認環境及停止功能。選用的 `PC-Background.cmd` 使用 Windows 子會話，需要系統支援與使用者確認，仍待不同硬體實測。一般前景執行不需要 OK-Manager。

## Android

1. 確認手機支援 64 位元 ARM，下載 APK，核對來源及檔案後依系統提示安裝。測試版套件名為 `tw.hsr.dispatch.debug`。
2. 開啟調度台，閱讀無障礙服務的畫面讀取與操作說明，再決定是否授權。遊戲保持前景，先試單一任務及停止。

## 任務與資料

「運行」會列出已選項目。按「編輯任務」調整全自動組合，執行時可查看進度和停止。遇到付款、條款或資源消耗提示請親自確認。選用 AI 辨識會把截圖送往你設定的服務，可能產生費用。

更新前先停止工作並備份。Windows 保留原目錄及 `userdata`，新版解壓到另一個資料夾。Android 測試包的簽章可能不同，無法覆蓋安裝時請保留原 App 及資料。

[回報問題](https://github.com/RokShaz/HSR-Assistant/issues)時請附平台、版本及重現步驟，移除 UID、帳號、金鑰及私人畫面。請勿公開完整執行紀錄。

## 開發

使用 Python 3.13，在安裝 NumPy、Pillow 的環境執行 `python -B -m unittest discover -s tests`。修改共用介面後執行 `python tools/web/build.py`。雙端建置、簽章檢查和發行條件見[工作流程](.github/workflows/build.yml)。[更新服務整合](docs/updates.md) · [AGPL-3.0](LICENSE) · [第三方授權](licenses/)
