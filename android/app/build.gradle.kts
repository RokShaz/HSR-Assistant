plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

dependencies {
    implementation("dev.rikka.shizuku:api:13.1.5")
    implementation("dev.rikka.shizuku:provider:13.1.5")
}

val phoneOnly = providers.gradleProperty("abi").getOrElse("arm64-v8a")
val python = providers.gradleProperty("python").getOrElse("python3.13")
val wheels = providers.gradleProperty("wheels").getOrElse(rootDir.resolve("wheels").path)

android {
    buildFeatures { aidl = true }
    namespace = "tw.hsr.dispatch"
    compileSdk = 36
    buildToolsVersion = "36.0.0"
    defaultConfig {
        applicationId = "tw.hsr.dispatch"
        minSdk = 30          // 讀畫面用的無障礙截圖從 Android 11 開始才有
        targetSdk = 35
        versionCode = 28
        versionName = "4.9"
        ndk { abiFilters += phoneOnly.split(",") }
    }
    signingConfigs {
        create("own") {
            val file = providers.gradleProperty("signFile").orNull
            if (file != null) {
                storeFile = file(file)
                storePassword = providers.gradleProperty("signPass").get()
                keyAlias = "hsr"
                keyPassword = providers.gradleProperty("signPass").get()
            }
        }
    }
    buildTypes {
        getByName("release") {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("own")
        }
        getByName("debug") {
            isDebuggable = true
            // 雲端簽章與玩家的正式版不同，讓測試版擁有獨立的資料和權限。
            applicationIdSuffix = ".debug"
            versionNameSuffix = "-debug"
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    androidResources { noCompress += listOf("onnx") }
    sourceSets.getByName("main").assets.srcDir(rootDir.resolve("payload"))
    lint { checkReleaseBuilds = false }
}

kotlin { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) } }

chaquopy {
    defaultConfig {
        version = "3.13"
        buildPython(python)
        pip {
            options("--no-deps", "--only-binary=:all:", "--find-links", wheels)
            install("numpy==2.5.4")
            install("onnxruntime==1.32.0")
        }
    }
    sourceSets {
        getByName("main") { srcDir(rootDir.resolve("python")) }
        getByName("debug") { srcDir(rootDir.resolve("debugpython")) }
    }
}

// 換了 wheels 裡的檔案就要重新安裝 Python 套件
tasks.matching { it.name.contains("PythonRequirements") }.configureEach { inputs.dir(wheels) }
