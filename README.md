<div align="center">

<img src="app/web/icon.svg" width="104" alt="星鐵調度台圖示">

# 星鐵調度台 · HSR-Assistant

在 Windows 和 Android 查看《崩壞：星穹鐵道》角色戰績、規劃兩隊與養成順序，或用畫面辨識執行日常任務。

[![Windows x64](https://img.shields.io/badge/Windows_10%2F11-x64-1856a8)](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.15/HSR-Auto-Windows-x64.zip)
[![Android 11+](https://img.shields.io/badge/Android_11%2B-arm64-187855)](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.15/HSR-Auto-Android-arm64.apk)
[![版本](https://img.shields.io/badge/4.9.0-beta.15-b45c09)](https://github.com/RokShaz/HSR-Assistant/releases/tag/v4.9.0-beta.15)
[![授權](https://img.shields.io/badge/license-AGPL--3.0-424b5a)](LICENSE)

[下載與安裝](#下載與安裝) · [匯入角色](#匯入角色) · [測試進度](#測試進度) · [第一次使用](#第一次使用) · [常見問題](#常見問題) · [回報問題](https://github.com/RokShaz/HSR-Assistant/issues)

</div>

**只想看角色或配隊？** 安裝後直接開啟「HoYoLAB 戰績」。查看官方面板不必啟動遊戲、授權 Shizuku 或設定 AI。要讓程式操作遊戲，再依[平台設定](#第一次使用)完成授權與試跑。

## 下載與安裝

目前提供 **4.9 Beta 15 測試版**。手機瀏覽 GitHub 時，可點下表直接下載，也可在發行頁展開 Assets。檔名沿用 HSR-Auto。

| 平台 | 4.9 Beta 15 | 啟動方式 |
| --- | --- | --- |
| Windows 10／11 x64 | **[下載 Windows 整合包](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.15/HSR-Auto-Windows-x64.zip)** | 完整解壓，雙擊最外層的 `start.bat` |
| Android 11 以上，arm64-v8a | **[下載 Android APK](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.15/HSR-Auto-Android-arm64.apk)** | 在手機上安裝，開啟「星鐵調度台」 |

Windows 包已內建 **MFAAvalonia、Python 3.13 和 .NET 10**。不用另外下載面板、匯入設定或安裝這兩個執行環境。

[版本說明與所有檔案](https://github.com/RokShaz/HSR-Assistant/releases/tag/v4.9.0-beta.15) · [SHA-256 校驗檔](https://github.com/RokShaz/HSR-Assistant/releases/download/v4.9.0-beta.15/SHA256SUMS.txt) · [歷次發行](https://github.com/RokShaz/HSR-Assistant/releases)

## 匯入角色

1. **開啟官方戰績。** Windows 從左側進入，需要 WebView2 Runtime。Android 從「總覽」進入，需要 Android System WebView。在官方頁登入綁定遊戲的 HoYoverse 帳號，核對伺服器，再按「全部角色」檢視面板。
2. **讀取繁中資料。** 回到繁體中文戰績總覽，展開角色面板。Android 若以手機版查看，先按「電腦版讀取」。按頂部讀取鍵，保持前景，等候完成，期間勿捲動畫面或切換帳號。
3. **核對後套用。** 確認名單、開拓者及三月七的命途，輸入遊戲內完整 UID，按「套用並規劃」。單憑公開 UID 無法讀取全部角色。
4. **檢查養成與隊伍。** 在「養成 → 核對裝備與行跡」確認光錐、行跡與六個遺器欄位。展開角色查看已讀的主副詞條，攻略推薦另列。換裝、升級、抽到新角色或戰績超過 24 小時後，請重新讀取。

### 切換帳號

先停止任務與排程，在**遊戲內**登入要使用的帳號，再到「總覽 → 切換帳號」。首次使用新帳號時，選一個登入位置並完成上述匯入。回到已有有效戰績的帳號時，輸入完整 UID，按「切換並重新規劃」。

> [!IMPORTANT]
> 調度台切換的是配隊與養成資料，遊戲客戶端仍保留原登入。啟動任務前請比對兩邊 UID。登入位置最多 5 個，Android 的位置 2 至 5 需要 WebView 支援多重設定檔。偏好與任務經驗會共用。

[帳號資料、登入隱私與遊戲畫面補讀](docs/hoyolab.md)

## 測試進度

| 功能 | Beta 15 可用範圍 | 使用前要確認 |
| --- | --- | --- |
| 戰績與養成 | 查看星魂、光錐、行跡、遺器和養成順序，記憶命途支援六項行跡 | 顯示值可能含星魂加成。未顯示的套裝、星級與強化上限需回遊戲確認 |
| 高難配隊 | 混沌回憶、虛構敘事、末日幻影各規劃兩隊，兩半成員不重複 | 先填當期弱點。平均練度不代表通關率，缺裝或生存位不足時自動排程會暫緩並列出原因 |
| 日常與體力 | 可單項試跑每日實訓、清體力，另可安排歷戰餘響和每日排程 | 先核對遊戲帳號、隊伍與資源消耗設定，再開排程 |
| 支線、主線、活動、探索與解謎 | 測試中。依畫面追蹤目標、記錄進度，卡住時可嘗試繞路或請求接手 | 受場景、版本和串流延遲影響，仍需人工核對特殊機關、跟隨事件和劇情選項 |

### 雷電雲手機實測

- **戰績讀取**　以 16 人及 33 人帳號測試切換。Beta 14 的 33 人名單逐一核對了 198 個遺器位置、52 件已穿戴遺器的 260 個主副詞條，以及 134 個行跡顯示值。未逐一驗證行跡樹小節點和套裝名稱。
- **配隊判斷**　實測兩隊平均練度都是 74，但一名生存角色缺光錐與位面飾品，另一名沒有遺器。調度台列出缺口並建議先養成。這輪驗證範圍是規劃結果，未進行高難實戰。
- **程式內升級**　Android 從 Beta 14 更新至 Beta 15 後保留登入、33 人名單和原匯入時間。Beta 15 在規劃規則變更時會用目前帳號 24 小時內的有效戰績重算舊計畫。Windows 已驗證發行檔校驗值，本輪未在 Windows 實機操作。

[雲手機測試紀錄](docs/ldcloud-checks.md) · [Beta 15 更新說明](https://github.com/RokShaz/HSR-Assistant/releases/tag/v4.9.0-beta.15)

### 支線與 AI 協助

調度台會比對任務標題、目標與操作後的畫面。追蹤欄消失或換了任務時，不直接判為完成。已驗證的路線可供下次尋路參考。連續戰敗會重新檢查隊員。

Windows 新安裝預設選用 Lumine 2，模型權重和 GPU 服務需另裝。服務未就緒時沿用本機流程。Android 需手動啟用。已辨識的機關優先使用離線解法，AI 在任務求助或活動代打時才介入。

**開發中，Beta 15 尚未包含**　[PR #10](https://github.com/RokShaz/HSR-Assistant/pull/10) 改善室內支線重新定位，已有「前往」時保留追蹤，並為大型遊戲資源下載加入定期進度紀錄。盧卡試煉的小飛懸停仍待驗證。

[任務記憶、尋路與本機攻略](docs/experience.md) · [Lumine 2 安裝及測試](docs/lumine2.md)

## 程式內更新

**從 Beta 8 開始**，兩端都可以直接查詢 GitHub Releases 和下載新版。舊版需要手動安裝一次。

| 平台 | 步驟 |
| --- | --- |
| Windows | 左側「版本更新」→「檢查更新」→「下載新版」。停止任務後按「準備安裝」，完成後按「關閉並重啟」。舊程式會留在安裝目錄下的 `.hsr-backup-` 資料夾。 |
| Android | 「設定」→「下載與更新」→「檢查更新」→「下載新版」。停止任務並關閉虛擬螢幕，按「開啟系統安裝程式」，依 Android 提示確認。 |

首次從舊版升級時，請保留 `tw.hsr.dispatch.debug` 測試版。新 APK 使用固定簽章與獨立的 `tw.hsr.dispatch` 套件，首次安裝需重新授權 Shizuku，舊資料不會自動轉移。請勿同時啟動兩個版本。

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

## 介面預覽

![星鐵調度台 Windows 總覽，顯示任務、助手狀態、排程與最近執行結果](docs/windows.jpg)

Windows 版在 MFAAvalonia 中直接開啟總覽。左側搜尋任務，右側查看最近執行結果。畫面示範初次使用時尚未安裝助手的狀態。設定完成後，「設定助手」會變成「開始執行」。

### Android 總覽與設定

<p align="center">
  <img src="docs/android.png" width="43%" alt="手機總覽與單項執行">
  <img src="docs/shizuku.png" width="40%" alt="Shizuku 授權前的設定頁">
</p>

以上為手機尺寸的介面預覽，使用模擬的助手與授權狀態。首屏顯示已選任務、完成步驟、執行方式及排程。

## 常見問題

**更新時如何保留設定？**

Windows 程式內更新會保留 `userdata` 及 `mfa/config`。Android 同套件、同簽章更新會沿用 App 資料。建議更新前備份，特別是從舊測試版移轉時。

**Windows 開不起來怎麼辦？**

確認解壓後有 `start.bat`、`mfa`、`runtime` 和 `dotnet`，並關閉重複執行的調度台。若仍無法啟動，請檢查 `mfa/logs`。可用 PowerShell 的 `Get-FileHash .\HSR-Auto-Windows-x64.zip` 比對校驗檔。

**可以在電腦背景執行嗎？**

`PC-Background.cmd` 提供實驗性的 Windows 子會話模式，需要系統支援和使用者確認。請先結束前景模式。一般執行不需要安裝 OK-Manager。

**需要 MirrorChyan 或 AI 金鑰嗎？**

目前直接從 GitHub 免費下載，MirrorChyan 尚未啟用。一般本機流程不需 AI 金鑰。開啟 AI 後畫面會傳給指定服務，使用雲端 API 可能產生費用。

## 回報與開發

遇到付款、條款或資源消耗提示請親自確認。[提交問題](https://github.com/RokShaz/HSR-Assistant/issues/new)時請附平台、版本、重現步驟和預期結果。請移除 UID、帳號、金鑰及私人畫面，避免公開完整紀錄。

使用 Python 3.13，在安裝 NumPy、Pillow 的環境執行 `python -B -m unittest discover -s tests`。修改共用介面後執行 `python tools/web/build.py`。建置 Windows 整合包另需 .NET SDK 8 或更新版本，由 `python tools/package_windows.py` 建立。

[建置流程](.github/workflows/build.yml) · [MFA 主介面](desktop/mfa/README.md) · [更新服務](docs/updates.md) · [AGPL-3.0](LICENSE) · [第三方授權](licenses/)

## 相關專案

- [MFAAvalonia](https://github.com/MaaXYZ/MFAAvalonia) 與 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 提供 Windows 主介面與指令執行框架。[隨附元件及對應原始碼](licenses/windows.md)
- [三月七小助手](https://github.com/moesnow/March7thAssistant) 提供部分 Windows 遊戲任務的執行能力。
- [Shizuku API 13.1.5](https://github.com/RikkaApps/Shizuku-API) 提供 Android ADB 授權與使用者服務。
- [OK-Manager](https://github.com/ok-oldking/ok-manager) 的任務管理與子會話操作方式提供了設計參考。

