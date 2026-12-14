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

/// A process that outlives the one starting it, with no window of its own (python's detached_kwargs): a
/// session of its own on macOS and Linux, a group of its own and no console on Windows. Answers its id
pub fn detached_spawn(command: &mut std::process::Command) -> std::io::Result<u32> {
    detached_child(command).map(|child| child.id())
}

/// a process that outlives the one starting it (detached_spawn), its child kept to ask whether it ended at once
pub fn detached_child(command: &mut std::process::Command) -> std::io::Result<std::process::Child> {
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        // SAFETY: setsid is safe to call between fork and exec; it touches nothing of the parent
        unsafe {
            command.pre_exec(|| {
                if libc::setsid() == -1 {
                    return Err(std::io::Error::last_os_error());
                }
                Ok(())
            });
        }
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NEW_PROCESS_GROUP: u32 = 0x0000_0200;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW);
    }
    command.spawn()
}

/// a process and its group ended for good (KILL): what a TERM did not end. Windows' taskkill /F ends it already
pub fn process_tree_kill(pid: u32) {
    #[cfg(unix)]
    {
        // SAFETY: signals only: the group of the process, else the process itself
        unsafe {
            let group = libc::getpgid(pid as libc::pid_t);
            if group < 0 || libc::killpg(group, libc::SIGKILL) != 0 {
                libc::kill(pid as libc::pid_t, libc::SIGKILL);
            }
        }
    }
    #[cfg(not(unix))]
    {
        let _ = pid;
    }
}

/// a process ended with what it started (its group, started detached): python's process_tree_end
pub fn process_tree_end(pid: u32) {
    #[cfg(windows)]
    {
        let mut command = std::process::Command::new("taskkill");
        command.args(["/PID", &pid.to_string(), "/T", "/F"]).stdout(std::process::Stdio::null()).stderr(std::process::Stdio::null());
        windowless(&mut command);
        let _ = command.status();
    }
    #[cfg(unix)]
    {
        // SAFETY: signals only: the group of the process, else the process itself
        unsafe {
            let group = libc::getpgid(pid as libc::pid_t);
            if group < 0 || libc::killpg(group, libc::SIGTERM) != 0 {
                libc::kill(pid as libc::pid_t, libc::SIGTERM);
            }
        }
    }
}

/// the name of this machine, as python's socket.gethostname() says it: who holds the lock of a run is
/// asked of its process only on the machine it ran on
pub fn host_name() -> String {
    #[cfg(unix)]
    {
        let mut buffer = [0u8; 256];
        // SAFETY: the buffer is large enough for a host name and is ended by gethostname
        let answer = unsafe { libc::gethostname(buffer.as_mut_ptr() as *mut libc::c_char, buffer.len()) };
        if answer != 0 {
            return String::new();
        }
        let end = buffer.iter().position(|byte| *byte == 0).unwrap_or(buffer.len());
        String::from_utf8_lossy(&buffer[..end]).into_owned()
    }
    #[cfg(windows)]
    {
        use windows_sys::Win32::System::SystemInformation::{ComputerNameDnsHostname, GetComputerNameExW};
        let mut buffer = [0u16; 256];
        let mut size = buffer.len() as u32;
        // SAFETY: size says how many characters the buffer holds; it is written with what was written
        let is_read = unsafe { GetComputerNameExW(ComputerNameDnsHostname, buffer.as_mut_ptr(), &mut size) } != 0;
        if is_read { String::from_utf16_lossy(&buffer[..size as usize]) } else { std::env::var("COMPUTERNAME").unwrap_or_default() }
    }
    #[cfg(not(any(unix, windows)))]
    {
        String::new()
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
        assert!(!host_name().is_empty());
    }
}

/// a command started with no window of its own on Windows (python's windowless_kwargs)
pub fn windowless(command: &mut std::process::Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    #[cfg(not(windows))]
    {
        let _ = command;
    }
}
