plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.wavecast.audio"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.wavecast.audio"
        minSdk = 26
        targetSdk = 34
        versionCode = 300
        versionName = "3.0.0"
    }

    signingConfigs {
        create("release") {
            val ksPath = System.getenv("WAVECAST_KEYSTORE")
            if (!ksPath.isNullOrBlank()) {
                storeFile = file(ksPath)
                storePassword = System.getenv("WAVECAST_KEYSTORE_PASS") ?: "wavecast123"
                keyAlias = System.getenv("WAVECAST_KEY_ALIAS") ?: "wavecast"
                keyPassword = System.getenv("WAVECAST_KEY_PASS") ?: "wavecast123"
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
            val ksPath = System.getenv("WAVECAST_KEYSTORE")
            signingConfig = if (!ksPath.isNullOrBlank()) {
                signingConfigs.getByName("release")
            } else {
                signingConfigs.getByName("debug")
            }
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
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
}
