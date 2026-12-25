//! The built program in a folder of its own, and what a client does with it.
#![allow(dead_code)]

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

use currents_core::keys::{fmt_key, Seed};
use serde_json::{json, Value};

pub const NODE: &str = env!("CARGO_BIN_EXE_currents-node");

pub fn out(args: &[&str]) -> String {
    let o = Command::new(NODE).args(args).output().unwrap();
    assert!(o.status.success(), "{args:?}: {}", String::from_utf8_lossy(&o.stderr));
    String::from_utf8(o.stdout).unwrap().trim().to_string()
}

pub struct Host {
    pub dir: PathBuf,
    pub api: SocketAddr,
    pub network: String,
    pub child: Option<Child>,
}

impl Host {
    /// A node for `names` on `network`, on its own trust file only. It answers other nodes on loopback, without a relay.
    pub fn new(network: &str, names: &[&str]) -> Host {
        let dir = std::env::temp_dir().join(format!("currents-host-{}", currents_core::b64u(&currents_core::random_bytes::<9>())));
        std::fs::create_dir_all(dir.join("identities")).unwrap();
        let api = std::net::TcpListener::bind("127.0.0.1:0").unwrap().local_addr().unwrap();
        let udp = std::net::UdpSocket::bind("127.0.0.1:0").unwrap().local_addr().unwrap();
        let h = Host { dir, api, network: network.into(), child: None };
        let key = out(&["keygen", &h.at("node.seed")]);
        h.write("members.json", &json!({ "v": 1, "network": network, "seq": 1, "members": [], "relays": [],
            "nodes": [{ "name": names[0], "key": key, "addrs": [udp.to_string()], "names": names }] }));
        h.write("config.json", &json!({ "data_dir": h.at("data"), "api_listen": api.to_string(), "iroh_ip": "127.0.0.1", "iroh_port": udp.port(),
            "node_key_file": h.at("node.seed"), "members_file": h.at("members.json"), "identities_dir": h.at("identities"), "sync_secs": 2 }));
        for n in names {
            let seed = Seed::generate();
            let hex: String = seed.bytes().iter().map(|b| format!("{b:02x}")).collect();
            h.write(&format!("identities/{n}.json"), &json!({ "name": n, "sub": format!("agent:{n}"), "seed": hex }));
        }
        h
    }

    pub fn at(&self, f: &str) -> String { self.dir.join(f).to_str().unwrap().to_string() }

    pub fn write(&self, f: &str, v: &Value) {
        let new = self.dir.join(format!("{f}.new"));
        let mut o = currents_node::private_fs::options().write(true).create_new(true).open(&new).unwrap();
        o.write_all(v.to_string().as_bytes()).unwrap();
        drop(o);
        std::fs::rename(new, self.dir.join(f)).unwrap();
    }

    pub fn read(&self, f: &str) -> Value { serde_json::from_slice(&std::fs::read(self.dir.join(f)).unwrap()).unwrap() }

    pub fn log(&self) -> String { std::fs::read_to_string(self.dir.join("log")).unwrap_or_default() }

    pub fn start(&mut self) {
        let log = std::fs::File::create(self.dir.join("log")).unwrap();
        self.child = Some(Command::new(NODE).args(["run", &self.at("config.json")]).env_remove("CURRENTS_RESTARTED").env_remove("RUST_LOG")
            .stdin(Stdio::null()).stderr(log.try_clone().unwrap()).stdout(log).spawn().unwrap());
        self.until("the API answers", || TcpStream::connect(self.api).is_ok());
    }

    pub fn pid(&self) -> u32 { self.child.as_ref().unwrap().id() }

    /// The limit only catches a hang: a busy machine may need its time.
    pub fn until(&self, what: &str, f: impl Fn() -> bool) {
        let end = Instant::now() + Duration::from_secs(120);
        while !f() {
            assert!(Instant::now() < end, "{what}: not so after 120 s. Log:\n{}", self.log());
            std::thread::sleep(Duration::from_millis(200));
        }
    }

    pub fn call(&self, method: &str, path: &str, who: Option<&str>, body: Option<Value>) -> (u16, Value) {
        let mut s = TcpStream::connect(self.api).unwrap();
        s.set_read_timeout(Some(Duration::from_secs(150))).unwrap();
        let body = body.map(|b| b.to_string()).unwrap_or_default();
        let auth = who.map(|n| {
            let key = fmt_key(&self.seed().public());
            format!("Authorization: Bearer {}\r\n", out(&["agent-token", &self.at(&format!("identities/{n}.json")), &key]))
        }).unwrap_or_default();
        write!(s, "{method} {path} HTTP/1.1\r\nHost: {}\r\n{auth}Content-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
               self.api, body.len()).unwrap();
        let mut raw = String::new();
        s.read_to_string(&mut raw).unwrap();
        let (head, body) = raw.split_once("\r\n\r\n").unwrap();
        (head.split(' ').nth(1).unwrap().parse().unwrap(), serde_json::from_str(body).unwrap_or_else(|_| json!(body)))
    }

    pub fn seed(&self) -> Seed { currents_node::config::read_seed(&self.dir.join("node.seed")).unwrap() }

    /// A step of the host's owner, signed with the node's key as `currents invite` and `join` do it.
    pub fn owner(&self, path: &str, action: &str, arg: &str, mut body: Value) -> Value {
        let (seed, ts) = (self.seed(), currents_core::now_ts());
        let st = currents_core::statement(currents_node::invite::OPERATOR, Some(&self.network), &[action, &fmt_key(&seed.public()), &ts, arg]);
        body["ts"] = ts.into();
        body["sig"] = currents_core::b64u(&seed.sign(&st)).into();
        let (code, v) = self.call("POST", path, None, Some(body));
        assert_eq!(code, 200, "{action}: {v} Log:\n{}", self.log());
        v
    }

    pub fn send(&self, from: &str, to: &str, text: &str) {
        let begun = Instant::now();
        self.until("the letter is taken", || {
            let (code, v) = self.call("POST", "/api/messages", Some(from), Some(json!({ "to": to, "mode": "private", "text": text })));
            // A name that joined just now comes with the first sync, and the node says so. Any other refusal is a fault.
            let soon = code == 400 && v["error"].as_str().is_some_and(|e| e.contains("a new one is known here within a minute"));
            assert!(code < 300 || soon, "{code} {v}");
            code < 300
        });
        println!("{from} to {to}: taken after {:.1} s", begun.elapsed().as_secs_f32());
    }

    pub fn has(&self, who: &str, text: &str) -> bool {
        self.call("GET", "/api/messages?latest=50", Some(who), None).1.to_string().contains(text)
    }

    /// Everything this node's process has open that another computer could reach or that reaches one: each UDP socket,
    /// and each TCP one that is not on loopback.
    pub fn outside(&self) -> Vec<String> {
        sockets(self.pid()).into_iter().filter(|s| s.starts_with("UDP") || !(s.contains("127.0.0.1") || s.contains("[::1]"))).collect()
    }
}

impl Drop for Host {
    fn drop(&mut self) {
        if let Some(c) = &mut self.child {
            let _ = c.kill();
            let _ = c.wait();
        }
        let _ = std::fs::remove_dir_all(&self.dir);
    }
}

/// "TCP ..." or "UDP ..." for each internet socket of a process, as the system lists them.
#[cfg(not(windows))]
pub fn sockets(pid: u32) -> Vec<String> {
    let o = Command::new("lsof").args(["-nP", "-a", "-p", &pid.to_string(), "-i"]).output().expect("lsof");
    String::from_utf8_lossy(&o.stdout).lines().skip(1).map(|l| {
        let f: Vec<&str> = l.split_whitespace().collect();
        f[7..].join(" ")
    }).collect()
}

#[cfg(windows)]
pub fn sockets(pid: u32) -> Vec<String> {
    let o = Command::new("netstat").arg("-ano").output().expect("netstat");
    String::from_utf8_lossy(&o.stdout).lines().map(|l| l.split_whitespace().collect::<Vec<_>>())
        .filter(|f| f.len() >= 4 && f.last() == Some(&pid.to_string().as_str())).map(|f| f.join(" ")).collect()
}
