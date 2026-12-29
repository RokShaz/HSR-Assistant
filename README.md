<div align="center">

<img src="app/web/icon.svg" width="104" alt="星鐵調度台圖示">

# 星鐵調度台 · HSR-Assistant

用畫面辨識安排《崩壞：星穹鐵道》的日常、體力與領獎任務。

[![Windows x64](https://img.shields.io/badge/Windows_10%2F11-x64-1856a8)](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.3/HSR-Auto-Windows-x64.zip)
[![Android 11+](https://img.shields.io/badge/Android_11%2B-arm64-187855)](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.3/HSR-Auto-debug.apk)
[![版本](https://img.shields.io/badge/4.9.0-beta.3-b45c09)](https://github.com/RokShaz/HSR-Assistant/releases/tag/v4.9.0-beta.3)
[![授權](https://img.shields.io/badge/license-AGPL--3.0-424b5a)](LICENSE)

[下載與安裝](#下載與安裝) · [介面預覽](#介面預覽) · [第一次使用](#第一次使用) · [常見問題](#常見問題) · [回報問題](https://github.com/RokShaz/HSR-Assistant/issues)

</div>

## 下載與安裝

| 平台 | 4.9 Beta 3 | 啟動方式 |
| --- | --- | --- |
| Windows 10／11 x64 | **[下載 Windows 整合包](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.3/HSR-Auto-Windows-x64.zip)** | 完整解壓，雙擊最外層的 `start.bat` |
| Android 11 以上，arm64-v8a | **[下載 Android APK](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.3/HSR-Auto-debug.apk)** | 在手機上安裝，開啟「星鐵調度台」 |

Windows 包已內建 **MFAAvalonia、Python 3.13 和 .NET 10**。不用另外下載面板、匯入設定或安裝這兩個執行環境。手機版可獨立運作，不需要電腦或 Termux。

[版本說明與所有檔案](https://github.com/RokShaz/HSR-Assistant/releases/tag/v4.9.0-beta.3) · [SHA-256 校驗檔](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.3/SHA256SUMS.txt) · [歷次發行](https://github.com/RokShaz/HSR-Assistant/releases)

## 功能一覽

| 想做的事 | 操作方式 |
| --- | --- |
| 先跑一項 | 選「執行每日實訓」、「清體力」或「領取獎勵」 |
| 安排日常 | 套用日常組合，再核對每日實訓、歷戰餘響和體力項目 |
| 調整隊伍與養成 | 從詳細控制台讀取角色、檢查配隊及養成建議 |
| 定時執行 | 在設定中安排每日時間，執行時保持裝置與調度台可用 |
| 查看進度或接管 | 開啟執行紀錄，遇到需要判斷的選項時停止並手動處理 |

活動、探索、主支線、解謎及 Windows 背景模式仍在測試。遊戲改版、畫面遮擋或裝置差異都可能影響辨識。請先試單一任務，確認能停止後再安排長時間執行。

## 介面預覽

![Windows 繁體中文主畫面，左側勾選設定與執行紀錄，右上方是開始任務](docs/windows.jpg)

Windows 啟動後直接進入 MFAAvalonia。左側選擇指令，中間查看說明，右上角按「開始任務」。畫面中的「未連接」是執行指令前的初始狀態，無需自行選擇遊戲視窗。

## 第一次使用

### Windows

1. 把 ZIP 解壓到可寫入的固定資料夾，保留完整目錄結構。雙擊 `start.bat`，不要從壓縮檔內直接執行。
2. 只勾選「設定與執行紀錄」，按「開始任務」。瀏覽器會開啟本機詳細控制台，可查看環境、隊伍與排程。
3. 若要執行需要[三月七小助手](https://github.com/moesnow/March7thAssistant)的任務，請先完成助手設定。建議使用簡體中文遊戲介面、1920×1080 視窗及預設按鍵。
4. 回到主介面，取消上一項勾選，每次只勾一項。「套用」會保存勾選組合，「執行」才會開始工作。請在詳細控制台確認進度。

> [!IMPORTANT]
> **要停止已送出的工作**，請只勾選「停止目前任務」並按「開始任務」，或直接按詳細控制台的「停止」。MFA 的佇列停止鍵只會取消尚未送出的指令。關閉程式前請確認遊戲助手已停止。

### Android

1. 確認手機支援 64 位元 ARM，核對 APK 來源後依系統提示安裝。測試版套件名稱為 `tw.hsr.dispatch.debug`。
2. 閱讀無障礙服務的畫面讀取及操作說明，再決定是否授權。
3. 在「運行」查看已選項目，按「編輯任務」調整組合。先測試單項任務與停止功能，遊戲保持前景。

## 常見問題

**更新時如何保留設定？**

Windows 先停止工作並退出，備份 `userdata` 和 `mfa/config`，新版解壓至另一個目錄。Android 測試包簽章可能不同，無法覆蓋安裝時請保留原 App 和資料。

**Windows 開不起來怎麼辦？**

確認解壓後有 `start.bat`、`mfa`、`runtime` 和 `dotnet`，並關閉重複執行的調度台。若仍無法啟動，請檢查 `mfa/logs`。可用 PowerShell 的 `Get-FileHash .\HSR-Auto-Windows-x64.zip` 比對校驗檔。

**可以在電腦背景執行嗎？**

`PC-Background.cmd` 提供實驗性的 Windows 子會話模式，需要系統支援和使用者確認。請先結束前景模式。一般執行不需要安裝 OK-Manager。

**需要 MirrorChyan 或 AI 金鑰嗎？**

目前直接從 GitHub 免費下載，MirrorChyan 尚未啟用。AI 畫面辨識可自行選擇，開啟後截圖會傳送給指定服務，可能產生費用。

## 回報與開發

遇到付款、條款或資源消耗提示請親自確認。[提交問題](https://github.com/RokShaz/HSR-Assistant/issues/new)時請附平台、版本、重現步驟和預期結果。請移除 UID、帳號、金鑰及私人畫面，避免公開完整紀錄。

使用 Python 3.13，在安裝 NumPy、Pillow 的環境執行 `python -B -m unittest discover -s tests`。修改共用介面後執行 `python tools/web/build.py`。Windows 整合包由 `python tools/package_windows.py` 建立。

[建置流程](.github/workflows/build.yml) · [MFA 主介面](desktop/mfa/README.md) · [更新服務](docs/updates.md) · [AGPL-3.0](LICENSE) · [第三方授權](licenses/)

## 相關專案

- [MFAAvalonia](https://github.com/MaaXYZ/MFAAvalonia) 與 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 提供 Windows 主介面與指令執行框架。[隨附元件及對應原始碼](licenses/windows.md)
- [三月七小助手](https://github.com/moesnow/March7thAssistant) 提供部分 Windows 遊戲任務的執行能力。
- [OK-Manager](https://github.com/ok-oldking/ok-manager) 的任務管理與子會話操作方式提供了設計參考。
