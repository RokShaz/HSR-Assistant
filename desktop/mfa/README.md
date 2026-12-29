# 星鐵調度台 4.9 · MFAAvalonia 控制面板（Windows 測試）

本包是 Project Interface V2 資源，需另備 MFAAvalonia 與星鐵調度台。提供開啟控制台、切換兩組任務和請求停止。操作會保存勾選，請先記下原有設定。任務仍由調度台負責執行。

1. 依[官方說明](https://github.com/MaaXYZ/MFAAvalonia#手动集成)準備 Windows x64 的 MFAAvalonia、相符的 MaaFramework 和 .NET 10 Runtime。另須安裝 Python 3.13，確認 py -3.13 可用。
2. 使用一份全新解壓的 MFAAvalonia。將本包的 interface.json 和 resource 放在 MFAAvalonia.exe 旁，請勿覆蓋其他專案。
3. 先用星鐵調度台電腦版的 desktop/start.bat 開啟瀏覽器，讓「星鐵調度台」頁籤保持前景。啟動 MFAAvalonia，選擇標題含「星鐵調度台」的瀏覽器視窗。面板可預覽視窗，請不要顯示私人內容。
4. 每次選一項執行。切換組合會改寫全自動勾選，不會啟動遊戲。執行中或已開每日排程時拒絕切換。回到調度台核對勾選，確認後再自行啟動。
5. 要停止遊戲任務請執行「停止調度台任務」或直接按調度台的「停止」。MFA 本身的停止鍵只會停下它的佇列。以調度台顯示為準。

本機控制僅用 127.0.0.1:8720，不接受其他網址。未設定 MirrorChyan。此包不含第三方程式。已用 MaaFramework 6.0.0 載入資源，尚未在 MFA 桌面視窗完成操作驗收。

[專案範本](https://github.com/MaaXYZ/MaaPracticeBoilerplate) · [MFAAvalonia](https://github.com/MaaXYZ/MFAAvalonia) · [調度台原始碼與 AGPL-3.0 授權](https://github.com/RokShaz/HSR-Assistant)
