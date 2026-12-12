//! The build of the window: Tauri's (its configuration, the icon of the executable, its commands), and the
//! icons of the build targets (app/app-target.yaml): the window of each target shows its own (main.rs
//! `target_icon`), whatever executable it was copied as.
use std::path::Path;

fn main() {
    let target_file = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../app/app-target.yaml");
    println!("cargo:rerun-if-changed={}", target_file.display());
    let text = std::fs::read_to_string(&target_file).expect("app/app-target.yaml is read");
    let value: serde_yaml::Value = serde_yaml::from_str(&text).expect("app/app-target.yaml is YAML");
    let mut line_list = Vec::new();
    for target in value["targetList"].as_sequence().expect("app-target.yaml: targetList") {
        let (Some(id), Some(icon)) = (target["id"].as_str(), target["icon"].as_str()) else { continue };
        let file = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../app/icon").join(icon).join("icon.ico");
        let file = file.canonicalize().unwrap_or_else(|_| panic!("the icon of the build target {id} is not found: {}", file.display()));
        println!("cargo:rerun-if-changed={}", file.display());
        line_list.push(format!("    ({id:?}, include_bytes!({:?})),", file.display().to_string()));
    }
    let out = Path::new(&std::env::var("OUT_DIR").expect("OUT_DIR")).join("target_icon.rs");
    std::fs::write(out, format!("/// the icon of each build target, by its id\npub const TARGET_ICON: &[(&str, &[u8])] = &[\n{}\n];\n", line_list.join("\n"))).expect("target_icon.rs is written");
    tauri_build::build()
}
