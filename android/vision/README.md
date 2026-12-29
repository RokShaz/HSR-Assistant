# ARM64 離線解謎除錯版

以乾淨的建置目錄操作，使用原本已備妥 Python 3.13、Android SDK 36、NDK 28.2.13676358、JDK 17、Gradle 8.13、CMake 3.31.6、Ninja 的環境。以下 PowerShell 從專案根目錄執行，假設已有 debug keystore，且 python、cmake、ninja、gradle 在 PATH。先依原本程序準備 Android wheels、libc++_shared.so 及 OCR 資料。模型和 llama.cpp 原始碼留在專案外，避免加入 Git。

## 取得與核對

建置時需網路或已核對的本機副本。使用 [llama.cpp 原始碼](https://github.com/ggml-org/llama.cpp/tree/7b923e60af99239b876f33c192b736623ab573cf) 和 [Qwen3-VL 2B Instruct](https://ollama.com/library/qwen3-vl:2b-instruct)。下載時請遵守各自授權。內含 llama.cpp MIT 和模型 Apache 2.0 授權檔。

```powershell
$ErrorActionPreference = "Stop"
$work = (New-Item -ItemType Directory ../vision-build).FullName
$rev = "7b923e60af99239b876f33c192b736623ab573cf"
$src = "$work/llama.cpp-$rev"
$ndk = "$env:ANDROID_HOME/ndk/28.2.13676358"
$bt = "$env:ANDROID_HOME/build-tools/36.0.0"
curl.exe -fSL "https://codeload.github.com/ggml-org/llama.cpp/zip/$rev" -o "$work/source.zip"
if ((Get-FileHash "$work/source.zip").Hash -ne '9E050F809E9E798AAF76231F9B991739046A5E5AFF29A66A7C14D321BC398AAA') { throw 'source' }
Expand-Archive "$work/source.zip" $work
Copy-Item "$src/LICENSE" "$work/LICENSE-llama.cpp.txt"
$base = 'https://registry.ollama.ai/v2/library/qwen3-vl'
curl.exe -fSL "$base/manifests/2b-instruct" -o "$work/manifest.json"
if ((Get-FileHash "$work/manifest.json").Hash -ne 'AFC393E3572C07DB0BC84AA460D928A16C75F3FBB9CA9E0DCCC4FBD2DAFB573E') { throw 'manifest' }
$parts = (Get-Content "$work/manifest.json" -Raw | ConvertFrom-Json).layers
$names = 'vision.gguf', 'projection.gguf', 'LICENSE-Qwen.txt'
foreach ($i in 0..2) {
    $hash = $parts[$i].digest
    $file = "$work/$($names[$i])"
    curl.exe -fSL "$base/blobs/$hash" -o $file
    if ((Get-FileHash $file).Hash -ne $hash.Substring(7)) { throw $file }
}
```

## 編譯與封裝

每步檢查退出碼，失敗時停止。普通 assembleDebug 沒有模型。package.py 會建立另一個未簽名檔，避開 Gradle 處理近 2 GB 的資產。輸出檔必須是新檔案。最後只用測試金鑰簽署。

```powershell
cmake -S android/vision -B "$work/arm" -G Ninja "-DCMAKE_TOOLCHAIN_FILE=$ndk/build/cmake/android.toolchain.cmake" "-DLLAMA_SOURCE=$src" -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-30 -DANDROID_STL=c++_shared -DCMAKE_BUILD_TYPE=Release -DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON
cmake --build "$work/arm" --target hsrvision
$lib = 'android/app/src/main/jniLibs/arm64-v8a'
& "$ndk/toolchains/llvm/prebuilt/windows-x86_64/bin/llvm-strip.exe" --strip-unneeded "$work/arm/libhsrvision.so" -o "$lib/libhsrvision.so"
python -B android/fix_wheels.py
python -B android/prepare_sources.py
python -B android/make_payload.py
gradle -p android :app:assembleDebug --offline -Pabi=arm64-v8a "-Ppython=$((Get-Command python).Source)"
python -B android/vision/package.py android/app/build/outputs/apk/debug/app-debug.apk --folder $work --output "$work/unsigned.apk"
& "$bt/zipalign.exe" -P 16 4 "$work/unsigned.apk" "$work/aligned.apk"
$apk = "$work/offline-debug.apk"
& "$bt/apksigner.bat" sign --ks "$HOME/.android/debug.keystore" --ks-pass pass:android --key-pass pass:android --ks-key-alias androiddebugkey --v4-signing-enabled false --out $apk "$work/aligned.apk"
& "$bt/apksigner.bat" verify --verbose $apk
& "$bt/zipalign.exe" -c -P 16 4 $apk
python -B android/vision/package.py $apk
python -B android/check_phone_package.py --apk $apk
```

## 手機驗收

第一次讀圖會在 noBackupFilesDir 解出 1,930,556,928 位元組的模型，重新啟動流程時會再核對檔案。系統回報低記憶體、扣除低記憶體門檻後不足 2.6 GB 或模型不完整都會停止模型推論。這是啟動前檢查，無法保證高負載時系統不終止程序。CPU 推論有 85 秒的中止檢查，Python 等待上限約 110 秒，使用者停止時會通知推論層取消。受限於當前運算或 I/O，取消可能延遲。

先在沒有帳號的測試裝置驗證 JNI 載入、合成圖、離線啟動、缺少空間與中斷。遊戲獲准恢復後，再分別測量截圖間隔、OCR、推論、觸控及任務目標變化。未驗收前不可用 CPU 影像運算耗時宣稱手機能完成限時關卡。
