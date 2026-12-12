//! Processes, the same on macOS, Linux and Windows (`dmt/util/process.py`): whether one still lives.
//! On Windows signal 0 is no probe; the process is opened and its exit code asked.

/// whether a process of this id lives (one of another user too)
pub fn pid_alive(pid: u32) -> bool {
    if pid == 0 {
        return false;
    }
    #[cfg(unix)]
    {
        // SAFETY: kill with signal 0 only checks whether the process may be signalled
        let answer = unsafe { libc::kill(pid as libc::pid_t, 0) };
        if answer == 0 {
            return true;
        }
        std::io::Error::last_os_error().raw_os_error() == Some(libc::EPERM)
    }
    #[cfg(windows)]
    {
        use windows_sys::Win32::Foundation::{CloseHandle, ERROR_ACCESS_DENIED, GetLastError};
        use windows_sys::Win32::System::Threading::{GetExitCodeProcess, OpenProcess, PROCESS_QUERY_LIMITED_INFORMATION};
        const STILL_ACTIVE: u32 = 259;
        // SAFETY: a handle opened here is closed here; nothing else is touched
        unsafe {
            let handle = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid);
            if handle.is_null() {
                // access denied means it exists (another user's); anything else, gone
                return GetLastError() == ERROR_ACCESS_DENIED;
            }
            let mut code = 0u32;
            let is_read = GetExitCodeProcess(handle, &mut code) != 0;
            CloseHandle(handle);
            is_read && code == STILL_ACTIVE
        }
    }
    #[cfg(not(any(unix, windows)))]
    {
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn this_process_lives_and_a_number_never_given_does_not() {
        assert!(pid_alive(std::process::id()));
        assert!(!pid_alive(0));
        assert!(!pid_alive(u32::MAX - 7));
    }
}
