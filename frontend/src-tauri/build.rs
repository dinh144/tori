fn main() {
    println!("cargo:rerun-if-env-changed=TORI_COUNTER_ORIGIN");
    tauri_build::try_build(
        tauri_build::Attributes::new()
            .app_manifest(tauri_build::AppManifest::new().commands(&["counter_request"])),
    )
    .expect("could not build the counter app manifest");
}
