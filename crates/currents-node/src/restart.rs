//! Starts this program anew, for when a thread of it is blocked for good: a thread cannot be stopped from outside, and
//! it keeps what it holds (a lock, the UDP port), so a new network inside the same process would not work either.

use std::ffi::OsString;
use std::process::Command;
use std::time::Duration;

/// Set for a program that was started this way: the one before it may still be about to let go of its ports.
pub const AFTER: &str = "CURRENTS_RESTARTED";

/// Starts the program anew with the same arguments, folder and log. The mail store is whole at any moment. Uses
/// nothing that a blocked thread could hold up, and returns only if it did not work.
pub fn now(why: &'static str) {
    say(move || tracing::error!("the node hangs: {why}; starting the program anew"));
    let mut args = std::env::args_os();
    let first = args.next();
    let rest: Vec<OsString> = args.collect();
    // By the name it was started with first: after an update, the path of the running program is a deleted file.
    for program in first.into_iter().chain(std::env::current_exe().ok().map(OsString::from)) {
        let mut c = Command::new(&program);
        c.args(&rest).env(AFTER, "1");
        let e = replace(c);
        say(move || tracing::error!("starting {} anew failed: {e}", program.to_string_lossy()));
    }
}

/// Writes to the log from another thread and waits a second at most: the blocked thread may hold the log.
fn say(line: impl FnOnce() + Send + 'static) {
    let (done, said) = std::sync::mpsc::channel();
    std::thread::spawn(move || {
        line();
        let _ = done.send(());
    });
    let _ = said.recv_timeout(Duration::from_secs(1));
}

/// The same process goes on with the new program, so a service manager and `node.pid` still have the right number.
#[cfg(unix)]
fn replace(mut c: Command) -> std::io::Error {
    std::os::unix::process::CommandExt::exec(&mut c)
}

#[cfg(not(unix))]
fn replace(mut c: Command) -> std::io::Error {
    // As `currents start` does it: no console window of its own.
    #[cfg(windows)]
    std::os::windows::process::CommandExt::creation_flags(&mut c, 0x8 | 0x200); // DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP
    match c.spawn() {
        Ok(_) => std::process::exit(1),
        Err(e) => e,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// This test's own program, started a second time, blocks one of its threads and starts itself anew.
    #[test]
    fn a_program_with_a_blocked_thread_starts_anew() {
        const FILE: &str = "CURRENTS_TEST_RESTART";
        let lines = |f: &std::path::Path| -> Vec<String> { std::fs::read_to_string(f).unwrap_or_default().lines().map(String::from).collect() };
        if let Some(file) = std::env::var_os(FILE) {
            use std::io::Write;
            let file = std::path::PathBuf::from(file);
            let mut f = std::fs::OpenOptions::new().append(true).create(true).open(&file).unwrap();
            writeln!(f, "{} {}", std::process::id(), std::env::var(AFTER).is_ok()).unwrap();
            drop(f);
            if lines(&file).len() > 1 { return; }
            let lock = std::sync::Arc::new(std::sync::Mutex::new(()));
            let held = lock.lock().unwrap();
            let l = lock.clone();
            std::thread::spawn(move || drop(l.lock()));
            now("a test");
            drop(held);
            panic!("still the old program");
        }
        let file = std::env::temp_dir().join(format!("currents-restart-{}", currents_core::b64u(&currents_core::random_bytes::<9>())));
        let status = Command::new(std::env::current_exe().unwrap())
            .args(["restart::tests::a_program_with_a_blocked_thread_starts_anew", "--exact"]).env(FILE, &file).env_remove(AFTER)
            .stdout(std::process::Stdio::null()).status().unwrap();
        for _ in 0..600 {
            if lines(&file).len() > 1 { break; }
            std::thread::sleep(Duration::from_millis(100));
        }
        let seen = lines(&file);
        let _ = std::fs::remove_file(&file);
        assert_eq!(seen.len(), 2, "{seen:?} {status}");
        assert!(seen[0].ends_with(" false") && seen[1].ends_with(" true"), "{seen:?}");
        #[cfg(unix)]
        {
            assert!(status.success(), "{status}");
            assert_eq!(seen[0].split(' ').next(), seen[1].split(' ').next(), "the same process goes on");
        }
    }
}
