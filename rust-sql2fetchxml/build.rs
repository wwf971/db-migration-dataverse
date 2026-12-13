//! The files of python's tool the Rust one carries in its executable, the very files python reads
//! (backend/dmt/sql2fetchxml/): the examples, and the templates of the programs written (csharp/,
//! javascript/). resource.rs lists them by their path under that folder.

use std::path::{Path, PathBuf};

fn walk(root: &Path, folder: &Path, out: &mut Vec<(String, PathBuf)>) {
    let Ok(read) = std::fs::read_dir(folder) else { return };
    let mut entry_list: Vec<PathBuf> = read.flatten().map(|entry| entry.path()).collect();
    entry_list.sort();
    for path in entry_list {
        if path.is_dir() {
            if path.file_name().is_some_and(|name| name == "__pycache__") {
                continue;
            }
            walk(root, &path, out);
        } else {
            let relative = path.strip_prefix(root).unwrap_or(&path).to_string_lossy().replace('\\', "/");
            out.push((relative, path));
        }
    }
}

fn main() {
    let manifest = PathBuf::from(std::env::var("CARGO_MANIFEST_DIR").expect("the folder of the crate"));
    let root = manifest.join("../backend/dmt/sql2fetchxml");
    let mut file_list = Vec::new();
    for part in ["example", "csharp", "javascript"] {
        let folder = root.join(part);
        println!("cargo:rerun-if-changed={}", folder.display());
        walk(&root, &folder, &mut file_list);
    }
    let mut text = String::from("/// the files of the tool, by their path under backend/dmt/sql2fetchxml/\npub static FILE_LIST: &[(&str, &[u8])] = &[\n");
    for (relative, path) in &file_list {
        let absolute = std::fs::canonicalize(path).unwrap_or_else(|_| path.clone());
        text.push_str(&format!("    ({relative:?}, include_bytes!({:?})),\n", absolute.to_string_lossy()));
    }
    text.push_str("];\n");
    let out = PathBuf::from(std::env::var("OUT_DIR").expect("the folder of what a build makes")).join("resource_list.rs");
    std::fs::write(out, text).expect("the list of the files");
}
