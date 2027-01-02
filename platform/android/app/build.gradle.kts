plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.xshanex.xsxstudio"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.xshanex.xsxstudio"
        minSdk = 26
        targetSdk = 34
        versionCode = 1
        versionName = "0.1.0"
    }
    // Release signing comes only from the environment -- never a
    // keystore path or password in the repo. Without these vars the
    // release build is unsigned (assembleRelease still works for
    // inspection; it just cannot be installed/published).
    val releaseKeystore = System.getenv("XSX_ANDROID_KEYSTORE")
    signingConfigs {
        if (releaseKeystore != null) {
            create("release") {
                storeFile = file(releaseKeystore)
                storePassword = System.getenv("XSX_ANDROID_STORE_PASSWORD")
                keyAlias = System.getenv("XSX_ANDROID_KEY_ALIAS")
                keyPassword = System.getenv("XSX_ANDROID_KEY_PASSWORD")
            }
        }
    }
    buildTypes {
        release {
            // Minify stays off until a release build is actually
            // exercised on a device; enabling R8 blind risks
            // breaking the companion for a size saving nobody asked
            // for. Revisit with a tested release candidate.
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            if (releaseKeystore != null) {
                signingConfig = signingConfigs.getByName("release")
            }
        }
        debug { isMinifyEnabled = false }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures {
        viewBinding = false
        buildConfig = false
    }
    packaging {
        resources {
            excludes += setOf(
                "META-INF/DEPENDENCIES",
                "META-INF/LICENSE*",
                "META-INF/NOTICE*",
                "META-INF/*.kotlin_module"
            )
        }
    }
    // No dependency-info blob in the APK: one less source of
    // build-to-build byte differences.
    dependenciesInfo {
        includeInApk = false
        includeInBundle = false
    }
    lint {
        abortOnError = true
        checkReleaseBuilds = true
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.recyclerview:recyclerview:1.3.2")
    implementation("androidx.activity:activity-ktx:1.9.2")
    // Deliberately no WebView, no networking/JSON library: HttpURLConnection
    // + org.json (platform) keep the companion small and the API layer isolated.
}
