plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.wanees.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.wanees.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0"
    }

    buildTypes {
        debug {
            // Debug-signed: sideloadable as-is (owner test build).
            isMinifyEnabled = false
        }
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    // Intentionally dependency-light: HTTP via HttpURLConnection,
    // JSON via org.json (both in the Android platform). Only the
    // Kotlin stdlib is pulled in (added by the Kotlin plugin).
}
