//! The files of python's tool carried in the executable (build.rs): the examples and the templates of the
//! programs, read by their path under backend/dmt/sql2fetchxml/, as python reads them there.

include!(concat!(env!("OUT_DIR"), "/resource_list.rs"));

/// the bytes of a file, None when the tool has none of that path
pub fn file_bytes(path: &str) -> Option<&'static [u8]> {
    FILE_LIST.iter().find(|(name, _)| *name == path).map(|(_, data)| *data)
}

/// a file as text, read as python's open(..., encoding='utf-8').read() reads it: its line breaks made \n
pub fn file_text(path: &str) -> Option<String> {
    file_bytes(path).map(|data| String::from_utf8_lossy(data).replace("\r\n", "\n").replace('\r', "\n"))
}

/// the files under a folder, by their path, in the order of their paths
pub fn file_list_under(folder: &str) -> Vec<(&'static str, &'static [u8])> {
    let prefix = format!("{folder}/");
    FILE_LIST.iter().filter(|(name, _)| name.starts_with(&prefix)).copied().collect()
}
