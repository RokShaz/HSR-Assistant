<div align="center">

<img src="app/web/icon.svg" width="104" alt="星鐵調度台圖示">

# 星鐵調度台 · HSR-Assistant

用畫面辨識安排《崩壞：星穹鐵道》的日常、體力與領獎任務。

[![Windows x64](https://img.shields.io/badge/Windows_10%2F11-x64-1856a8)](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.11/HSR-Auto-Windows-x64.zip)
[![Android 11+](https://img.shields.io/badge/Android_11%2B-arm64-187855)](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.11/HSR-Auto-Android-arm64.apk)
[![版本](https://img.shields.io/badge/4.9.0-beta.11-b45c09)](https://github.com/RokShaz/HSR-Assistant/releases/tag/v4.9.0-beta.11)
[![授權](https://img.shields.io/badge/license-AGPL--3.0-424b5a)](LICENSE)

[下載與安裝](#下載與安裝) · [介面預覽](#介面預覽) · [第一次使用](#第一次使用) · [常見問題](#常見問題) · [回報問題](https://github.com/RokShaz/HSR-Assistant/issues)

</div>

## 下載與安裝

| 平台 | 4.9 Beta 11 | 啟動方式 |
| --- | --- | --- |
| Windows 10／11 x64 | **[下載 Windows 整合包](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.11/HSR-Auto-Windows-x64.zip)** | 完整解壓，雙擊最外層的 `start.bat` |
| Android 11 以上，arm64-v8a | **[下載 Android APK](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.11/HSR-Auto-Android-arm64.apk)** | 在手機上安裝，開啟「星鐵調度台」 |

Windows 包已內建 **MFAAvalonia、Python 3.13 和 .NET 10**。不用另外下載面板、匯入設定或安裝這兩個執行環境。

[版本說明與所有檔案](https://github.com/RokShaz/HSR-Assistant/releases/tag/v4.9.0-beta.11) · [SHA-256 校驗檔](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.11/SHA256SUMS.txt) · [歷次發行](https://github.com/RokShaz/HSR-Assistant/releases)

## HoYoLAB 官方戰績

Windows 左側與 Android 總覽都有「HoYoLAB 戰績」。登入後可直接查看角色，確認遊戲 UID 後可用戰績規劃隊伍與養成。[操作方式、隱私和限制](docs/hoyolab.md)

## 程式內更新

**從 Beta 8 開始**，兩端都可以直接查詢 GitHub Releases 和下載新版。舊版需要手動安裝一次。

| 平台 | 步驟 |
| --- | --- |
| Windows | 左側「版本更新」→「檢查更新」→「下載新版」。停止任務後按「準備安裝」，完成後按「關閉並重啟」。舊程式會留在安裝目錄下的 `.hsr-backup-` 資料夾。 |
| Android | 「設定」→「下載與更新」→「檢查更新」→「下載新版」。停止任務並關閉虛擬螢幕，按「開啟系統安裝程式」，依 Android 提示確認。 |

首次從舊版升級時，請保留 `tw.hsr.dispatch.debug` 測試版。新 APK 使用固定簽章與獨立的 `tw.hsr.dispatch` 套件，首次安裝需重新授權 Shizuku，舊資料不會自動轉移。請勿同時啟動兩個版本。

## 功能一覽

| 想做的事 | 操作方式 |
| --- | --- |
| 先跑一項 | 在「單項執行」選每日實訓或清體力 |
| 安排日常 | 在「任務」核對每日實訓、歷戰餘響和體力項目 |
| 調整隊伍與養成 | 從詳細控制台讀取角色、檢查配隊及養成建議 |
| 定時執行 | 在設定中安排每日時間，執行時保持裝置與調度台可用 |
| 查看進度或接管 | 開啟執行紀錄，遇到需要判斷的選項時停止並手動處理 |

活動、探索、主支線、解謎及 Windows 背景模式仍在測試。遊戲改版、畫面遮擋或裝置差異都可能影響辨識。請先試單一任務，確認能停止後再安排長時間執行。

[任務記憶、尋路策略與本機攻略比對](docs/experience.md)

## 介面預覽

![星鐵調度台 Windows 總覽，顯示任務、助手狀態、排程與最近執行結果](docs/windows.jpg)

Windows 版在 MFAAvalonia 中直接開啟總覽。左側搜尋任務，右側查看最近執行結果。畫面示範初次使用時尚未安裝助手的狀態。設定完成後，「設定助手」會變成「開始執行」。

### Android 總覽與設定

<p align="center">
  <img src="docs/android.png" width="43%" alt="手機總覽與單項執行">
  <img src="docs/shizuku.png" width="40%" alt="Shizuku 授權前的設定頁">
</p>

以上為手機尺寸的介面預覽，使用模擬的助手與授權狀態。首屏顯示已選任務、完成步驟、執行方式及排程。

## 第一次使用

### Windows

1. 完整解壓 ZIP 到可寫入的資料夾，雙擊最外層的 `start.bat`。
2. 按「設定助手」，依本機網頁提示完成[三月七小助手](https://github.com/moesnow/March7thAssistant)設定並確認遊戲路徑。建議使用簡體中文遊戲介面、1920×1080 視窗及預設按鍵。
3. 先用「單項執行」測試每日實訓。按 Ctrl + K 搜尋任務，在「任務」頁加入或移除項目，變更會自動儲存。
4. 核對總覽清單後按「開始執行」。需要定時開跑時，在「每日排程」輸入 24 小時制時間，並保持程式開啟。修改任務前請先停用排程。

> [!IMPORTANT]
> 執行中按「停止執行」可直接通知調度服務。請在「執行紀錄」確認停止後再關閉程式。使用進階「MFA 工作台」時，其佇列停止鍵只會取消尚未送出的指令，可按右下角「返回總覽」處理已送出的工作。

### Android

1. 確認手機支援 64 位元 ARM，核對 APK 來源後依系統提示安裝。固定簽章的套件名稱為 `tw.hsr.dispatch`。
2. 依 [Shizuku 使用者手冊](https://shizuku.rikka.app/zh-hant/guide/setup/) 啟動 **Shizuku 13 或更新版的 ADB 模式**，確認手機已解鎖。遊戲操作只使用 Shizuku，不需開啟無障礙服務。授權會提供 ADB 層級的能力，請只授權可信版本，可透過 Shizuku 撤銷。
3. 先退出主螢幕上的遊戲。在調度台「設定 → 執行方式」按「要求授權」，確認授權後按「建立虛擬螢幕」。
4. 按「在虛擬螢幕開啟遊戲」，再按「查看當前畫面」。確認快照顯示正確後，回到「總覽」試跑一項任務。
5. 執行中可在總覽按「停止」。關閉虛擬螢幕可能結束遊戲，請先儲存進度，再回設定關閉。

### Android 虛擬螢幕與排程

- 遊戲在 1280 × 720 的虛擬螢幕上運行。調度台會檢查遊戲視窗，再送出手勢。若畫面全黑、無法觸控或遊戲出現在主螢幕，請停止並關閉虛擬螢幕。
- 要使用每日排程，請先確認遊戲畫面，並保持調度台、Shizuku 和虛擬螢幕運作。倒數時可在總覽取消。未連線時會略過該次執行。
- 連線中斷後需要手動重建螢幕，不會改在主螢幕操作。裝置相容性仍在測試，尚未完成實機遊戲驗證，無法保證鎖屏或熄屏執行。

## 常見問題

**更新時如何保留設定？**

Windows 程式內更新會保留 `userdata` 及 `mfa/config`。Android 同套件、同簽章更新會沿用 App 資料。建議更新前備份，特別是從舊測試版移轉時。

**Windows 開不起來怎麼辦？**

確認解壓後有 `start.bat`、`mfa`、`runtime` 和 `dotnet`，並關閉重複執行的調度台。若仍無法啟動，請檢查 `mfa/logs`。可用 PowerShell 的 `Get-FileHash .\HSR-Auto-Windows-x64.zip` 比對校驗檔。

**可以在電腦背景執行嗎？**

`PC-Background.cmd` 提供實驗性的 Windows 子會話模式，需要系統支援和使用者確認。請先結束前景模式。一般執行不需要安裝 OK-Manager。

**需要 MirrorChyan 或 AI 金鑰嗎？**

目前直接從 GitHub 免費下載，MirrorChyan 尚未啟用。Windows 預設啟用 [Lumine 2](docs/lumine2.md)，權重及 GPU 服務需另外安裝，未就緒時沿用本機流程。Android 可手動啟用。開啟 AI 後畫面會傳給指定服務，使用雲端 API 可能產生費用。

## 回報與開發

遇到付款、條款或資源消耗提示請親自確認。[提交問題](https://github.com/RokShaz/HSR-Assistant/issues/new)時請附平台、版本、重現步驟和預期結果。請移除 UID、帳號、金鑰及私人畫面，避免公開完整紀錄。

使用 Python 3.13，在安裝 NumPy、Pillow 的環境執行 `python -B -m unittest discover -s tests`。修改共用介面後執行 `python tools/web/build.py`。建置 Windows 整合包另需 .NET SDK 8 或更新版本，由 `python tools/package_windows.py` 建立。

[建置流程](.github/workflows/build.yml) · [MFA 主介面](desktop/mfa/README.md) · [更新服務](docs/updates.md) · [AGPL-3.0](LICENSE) · [第三方授權](licenses/)

## 相關專案

- [MFAAvalonia](https://github.com/MaaXYZ/MFAAvalonia) 與 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 提供 Windows 主介面與指令執行框架。[隨附元件及對應原始碼](licenses/windows.md)
- [三月七小助手](https://github.com/moesnow/March7thAssistant) 提供部分 Windows 遊戲任務的執行能力。
- [Shizuku API 13.1.5](https://github.com/RikkaApps/Shizuku-API) 提供 Android ADB 授權與使用者服務。
- [OK-Manager](https://github.com/ok-oldking/ok-manager) 的任務管理與子會話操作方式提供了設計參考。
