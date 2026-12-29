# 下載與更新服務

[GitHub Releases](https://github.com/RokShaz/HSR-Assistant/releases) 提供完整包和 SHA-256。Windows x64 已整合 MFAAvalonia，Android arm64-v8a 使用獨立 APK。測試標籤產生 Pre-release，不自動安裝，不向 MirrorChyan 上傳。

## MirrorChyan 接入條件

1. 向[官方](https://github.com/MirrorChyan/docs)提供本庫和已驗證的 Release，確認 Windows ZIP、Android APK 是否能免費查詢與下載、流量限制、是否顯示在專案列表，以及正式版與測試版能否各自發行。MFA 資源不使用上游介面的 RID。
2. 取得官方驗證的上傳和日誌 PR，核對各 RID、平台和通道。[前端平台選擇](https://github.com/MirrorChyan/user-frontend/blob/a231ad7c8314e3ffe83336468960aebc43cb4163/src/lib/utils/support.ts) 的顯示名稱可能與查詢值不同。[後端 beta 選擇](https://github.com/MirrorChyan/resource-backend/blob/a8a11b43d43a69e42fff1afe23976c02684039f0/internal/logic/version.go#L1139-L1154) 會比較正式與測試版，需獨立資源避免混用。
3. [版本查詢](https://github.com/MirrorChyan/resource-backend/blob/a8a11b43d43a69e42fff1afe23976c02684039f0/internal/interfaces/rest/handler/version.go#L350-L443) 的空 CDK 回應仍含版本及日誌。查詢會被統計。未核准前 app/updates.py 的 RESOURCES 保持空白。現有檢查只辨識數字版號，接入前需對齊預發行命名。上傳金鑰僅存 Actions Secrets，勿記錄 CDK 或完整下載網址。
4. 上線前測試平台隔離、拒絕降級、逾時與無權限回退。以同一來源的完整包和 SHA-256 核對，驗證 Android 套件名、版本碼、簽章延續及系統安裝確認，驗證 Windows 停止後更新及回復。尚未啟用鏡像下載或自動安裝。
