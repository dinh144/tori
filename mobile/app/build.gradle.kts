plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.roborazzi)
}

kotlin {
    jvmToolchain {
        languageVersion = JavaLanguageVersion.of(21)
        vendor = JvmVendorSpec.ADOPTIUM
    }
}

android {
    val debugHttps = rootProject.file(".debug-https/res")
    val hasDebugCertificate = debugHttps.resolve("raw/debug_localhost.pem").isFile

    namespace = "vn.tori.shop"
    compileSdk {
        version = release(37) { minorApiLevel = 2 }
    }

    defaultConfig {
        applicationId = "vn.tori.shop"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        // 32-bit phones do not run ARCore; x86_64 is the emulator.
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }

    buildTypes {
        // The web origin serves both /api and the pictures. `adb reverse` makes localhost this computer, see README.
        debug {
            val scheme = if (hasDebugCertificate) "https" else "http"
            buildConfigField("String", "ORIGIN", "\"${providers.gradleProperty("tori.origin").getOrElse("$scheme://localhost:5173")}\"")
        }
        // For testers' phones: the live shop, signed with the debug key and with the testers' 3D menu.
        create("beta") {
            initWith(getByName("debug"))
            isDebuggable = false
            buildConfigField("String", "ORIGIN", "\"${providers.gradleProperty("tori.origin").getOrElse("https://18-142-200-120.sslip.io")}\"")
        }
        release { buildConfigField("String", "ORIGIN", "\"${providers.gradleProperty("tori.origin").getOrElse("https://tori.invalid")}\"") }
    }

    sourceSets.getByName("debug") {
        if (hasDebugCertificate) {
            res.setSrcDirs(listOf("src/debug/https/res", debugHttps))
        }
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    androidResources { localeFilters += listOf("en", "vi") }

    testOptions {
        unitTests {
            // Robolectric reads the app's strings, fonts and themes.
            isIncludeAndroidResources = true
            // Roborazzi's advice: draws shadows and shapes as a phone does.
            all { it.systemProperties["robolectric.pixelCopyRenderMode"] = "hardware" }
        }
    }
}

// The screenshots CI compares against; record them again with the Android workflow's `record` input.
roborazzi {
    outputDir.set(file("src/test/screenshots"))
    compare { outputDir.set(file("build/outputs/roborazzi")) }
}

dependencies {
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.material3)
    implementation(libs.activity.compose)
    implementation(libs.lifecycle.runtime.compose)
    implementation(libs.arsceneview)
    implementation(libs.arcore)
    implementation(libs.appcompat)
    implementation(libs.browser)
    implementation(libs.lifecycle.viewmodel.compose)
    implementation(libs.navigation3.runtime)
    implementation(libs.navigation3.ui)
    implementation(libs.serialization.json)
    implementation(libs.retrofit)
    implementation(libs.retrofit.serialization)
    implementation(libs.okhttp)
    implementation(libs.coil.compose)
    implementation(libs.coil.network.okhttp)

    testImplementation(libs.junit)
    testImplementation(libs.coroutines.test)
    testImplementation(libs.okhttp.mockwebserver)
    testImplementation(libs.robolectric)
    testImplementation(libs.compose.ui.test.junit4)
    testImplementation(libs.roborazzi)
    // The empty activity that createComposeRule starts.
    debugImplementation(libs.compose.ui.test.manifest)
}
