# 下載與更新服務

[GitHub Releases](https://github.com/RokShaz/HSR-Assistant/releases) 提供完整包和 SHA-256。Windows x64 已整合 MFAAvalonia，Android arm64-v8a 使用獨立 APK。測試標籤產生 Pre-release，不自動安裝，不向 MirrorChyan 上傳。

## GitHub 更新流程

兩端使用 `app/release.txt` 的版本，標籤必須為其前面加 v。按下檢查後讀取此倉庫最近 30 筆 Release，以版本號比較正式版和 Beta，略過草稿及不符平台的資產。下載時檢查長度和 GitHub 資產的 SHA-256，安裝前再次驗證。

Windows 只接受整合包內的預期路徑，關閉主介面後由獨立程序替換，保留使用者資料與舊程式備份。若替換失敗或新版程序立即退出，嘗試回復舊版。更新前請預留兩份解壓空間。

Android 發布版使用 GitHub Actions Secrets 的 HSR_ANDROID_KEYSTORE 及 HSR_ANDROID_PASSWORD。僅標籤推送在簽署步驟讀取金鑰，並比對公開憑證指紋。請勿更換金鑰或重設版本碼。Android 會先檢查套件名、版本碼及目前安裝的簽章，新 APK 透過唯讀 URI 交給系統安裝程式確認。

## MirrorChyan 接入條件

1. 向[官方](https://github.com/MirrorChyan/docs)提供本庫和已驗證的 Release，確認 Windows ZIP、Android APK 是否能免費查詢與下載、流量限制、是否顯示在專案列表，以及正式版與測試版能否各自發行。MFA 資源不使用上游介面的 RID。
2. 取得官方驗證的上傳和日誌 PR，核對各 RID、平台和通道。[前端平台選擇](https://github.com/MirrorChyan/user-frontend/blob/a231ad7c8314e3ffe83336468960aebc43cb4163/src/lib/utils/support.ts) 的顯示名稱可能與查詢值不同。[後端 beta 選擇](https://github.com/MirrorChyan/resource-backend/blob/a8a11b43d43a69e42fff1afe23976c02684039f0/internal/logic/version.go#L1139-L1154) 會比較正式與測試版，需獨立資源避免混用。
3. [版本查詢](https://github.com/MirrorChyan/resource-backend/blob/a8a11b43d43a69e42fff1afe23976c02684039f0/internal/interfaces/rest/handler/version.go#L350-L443) 的空 CDK 回應仍含版本及日誌。查詢會被統計。未核准前 app/updates.py 的 RESOURCES 保持空白。現有檢查只辨識數字版號，接入前需對齊預發行命名。上傳金鑰僅存 Actions Secrets，勿記錄 CDK 或完整下載網址。
4. 上線前測試平台隔離、拒絕降級、逾時與無權限回退。以同一來源的完整包和 SHA-256 核對，驗證 Android 套件名、版本碼、簽章延續及系統安裝確認，驗證 Windows 停止後更新及回復。尚未啟用鏡像下載或自動安裝。
