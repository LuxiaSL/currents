//! The built program: one that was started anew has nobody who would start it again, so it does not give up.
#![cfg(unix)]

use std::io::{BufRead, BufReader};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

const NODE: &str = env!("CARGO_BIN_EXE_currents-node");

fn out(args: &[&str]) -> String {
    let o = Command::new(NODE).args(args).output().unwrap();
    assert!(o.status.success(), "{args:?}: {}", String::from_utf8_lossy(&o.stderr));
    String::from_utf8(o.stdout).unwrap().trim().to_string()
}

#[test]
fn a_node_started_anew_waits_for_its_port() {
    let dir = std::env::temp_dir().join(format!("currents-start-{}", currents_core::b64u(&currents_core::random_bytes::<9>())));
    std::fs::create_dir_all(dir.join("identities")).unwrap();
    let at = |f: &str| dir.join(f).to_str().unwrap().to_string();
    let key = out(&["keygen", &at("node.seed")]);
    let members = serde_json::json!({ "v": 1, "network": out(&["network-id"]), "seq": 1, "members": [], "relays": [],
        "nodes": [{ "name": "a", "key": key, "addrs": [], "names": ["ada"] }] });
    std::fs::write(at("members.json"), members.to_string()).unwrap();
    // Somebody else has the port.
    let taken = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let addr = taken.local_addr().unwrap();
    let config = serde_json::json!({ "data_dir": at("data"), "api_listen": addr.to_string(), "iroh_port": 0,
        "node_key_file": at("node.seed"), "members_file": at("members.json"), "identities_dir": at("identities") });
    std::fs::write(at("config.json"), config.to_string()).unwrap();
    for f in ["members.json", "config.json"] {
        use std::os::unix::fs::PermissionsExt;
        std::fs::set_permissions(at(f), std::fs::Permissions::from_mode(0o600)).unwrap();
    }

    let first = Command::new(NODE).args(["run", &at("config.json")]).env_remove("CURRENTS_RESTARTED").output().unwrap();
    assert!(!first.status.success(), "one that somebody has just started tells them at once");

    let mut child = Command::new(NODE).args(["run", &at("config.json")]).env("CURRENTS_RESTARTED", "1")
        .stdout(Stdio::piped()).stderr(Stdio::null()).spawn().unwrap();
    let (tell, log) = std::sync::mpsc::channel();
    let lines = BufReader::new(child.stdout.take().unwrap()).lines();
    std::thread::spawn(move || lines.map_while(Result::ok).for_each(|l| { let _ = tell.send(l); }));
    let until = |what: &str| {
        let end = Instant::now() + Duration::from_secs(180);
        let mut seen = Vec::new();
        while let Ok(l) = log.recv_timeout(end.saturating_duration_since(Instant::now())) {
            if l.contains(what) { return Ok(()); }
            seen.push(l);
        }
        Err(format!("no {what:?} in {seen:#?}"))
    };
    let failed = until("next try in");
    drop(taken);
    let up = until("HTTP API on");
    let ended = child.try_wait().unwrap();
    child.kill().unwrap();
    child.wait().unwrap();
    std::fs::remove_dir_all(&dir).unwrap();
    failed.unwrap();
    up.unwrap();
    assert!(ended.is_none(), "it is still the same process");
}
