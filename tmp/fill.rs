//! Test data for the #159 load test: the stores of three nodes with one shared history, every message sealed, signed
//! and stored through this release's own code. All names and keys are made up here.
//! Nobody writes to the first QUIET agents here, and the west node holds FILL_BEHIND messages the others lack.
//! FILL_N messages over FILL_DAYS days go to FILL_OUT/{main,east,west}/mail.sqlite; FILL_OUT/seeds.json has the rest.
use std::collections::HashMap;

use anyhow::{anyhow, ensure, Result};
use islandmail_core::envelope::{Draft, PostStatement};
use islandmail_core::keys::{fmt_key, x25519_public, PublicKey, Seed};
use islandmail_core::room::{dm_id, mentions_in, room_to, Event, Meta};
use islandmail_core::{b64u, now_millis, ts_from_millis, Attest, Body, Cert, Envelope, MemberList, Mode, NodeEntry};

use crate::node::{Caller, Node, Opts};
use crate::store::{Query, Store};

const DAY: i64 = 86_400_000;
const HOSTS: [&str; 3] = ["main", "east", "west"];
const PREFIXES: [&str; 3] = ["lab.", "east.", "west."];
const ROOMS: usize = 12;
const QUIET: usize = 5;
const WORDS: [&str; 24] = ["the", "run", "finished", "with", "new", "numbers", "for", "each", "sample", "and", "we", "should",
    "compare", "them", "before", "changing", "another", "setting", "because", "results", "from", "yesterday", "looked", "odd"];

struct Rng(u64);

impl Rng {
    fn unit(&mut self) -> f64 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        (self.0 >> 11) as f64 / (1u64 << 53) as f64
    }
    fn below(&mut self, n: usize) -> usize {
        ((self.unit() * n as f64) as usize).min(n - 1)
    }
    /// 0..n, about 1/k for the k-th: a few agents get most of the mail, many get little.
    fn skewed(&mut self, n: usize) -> usize {
        ((((n + 1) as f64).powf(self.unit()) - 1.0) as usize).min(n - 1)
    }
}

struct Person {
    name: String,
    seed: Seed,
    host: usize,
    cert: Cert,
}

#[test]
#[ignore]
fn fill_stores() -> Result<()> {
    let n: usize = std::env::var("FILL_N")?.parse()?;
    let days: i64 = std::env::var("FILL_DAYS")?.parse()?;
    let behind: usize = std::env::var("FILL_BEHIND")?.parse()?;
    let words: usize = std::env::var("FILL_WORDS")?.parse()?;
    let mut apart = std::collections::HashSet::new();
    let sizes: [usize; 3] = [std::env::var("FILL_LOCAL")?.parse()?, 8, 8];
    let out = std::path::PathBuf::from(std::env::var("FILL_OUT")?);
    let now = now_millis();
    let start = now - days * DAY;
    let mut rng = Rng(0x1590_1590_1590_1591);

    let seeds: Vec<Seed> = HOSTS.iter().map(|_| Seed::generate()).collect();
    let list = MemberList {
        v: 1,
        network: b64u(&islandmail_core::random_bytes::<32>()),
        seq: 1,
        members: vec![],
        nodes: (0..3)
            .map(|i| NodeEntry { name: HOSTS[i].into(), key: fmt_key(&seeds[i].public()), addrs: vec![], names: vec![PREFIXES[i].into()] })
            .collect(),
        homes: vec![],
        relays: vec![],
    };
    list.validate()?;

    let mut people = Vec::new();
    for host in 0..3 {
        for i in 0..sizes[host] {
            let (name, seed) = (format!("{}a{:02}", PREFIXES[host], i + 1), Seed::generate());
            let cert = Cert::issue(&seeds[host], &name, &seed.public(), &ts_from_millis(start - DAY));
            people.push(Person { name, seed, host, cert });
        }
    }
    // Who gets how much mail: a fixed shuffle, most first.
    let mut rank: Vec<usize> = (0..people.len()).collect();
    for i in (1..rank.len()).rev() {
        rank.swap(i, rng.below(i + 1));
    }

    let mut nodes = Vec::new();
    for (i, host) in HOSTS.iter().enumerate() {
        std::fs::create_dir_all(out.join(host))?;
        let store = Store::open(&out.join(host).join("mail.sqlite"))?;
        store.conn().execute_batch("PRAGMA synchronous=OFF")?;
        store.bind_roster(&seeds[i].public(), &list)?;
        let node = Node::new(store, list.clone(), seeds[i].clone(), Opts::default(), tokio::sync::mpsc::channel(32).0);
        for p in &people {
            node.take_cert(&p.cert)?;
        }
        nodes.push(node);
    }
    let agents = nodes[0].agents();
    ensure!(agents.len() == people.len(), "every agent is certified");
    let node_keys: Vec<PublicKey> = seeds.iter().map(|s| s.public()).collect();
    let rooms: Vec<(usize, String)> = (0..ROOMS).map(|k| (rank[k * 2], format!("{}/room-{k}", people[rank[k * 2]].name))).collect();

    let mut last: HashMap<String, String> = HashMap::new();
    let mut bytes = 0usize;
    for i in 0..n + behind {
        // The last ones are the west agents' mail of the past day and a half: only the west node has it.
        let only_west = i >= n;
        let ts = ts_from_millis(if only_west { now - 600_000 - DAY * 3 / 2 * (n + behind - i) as i64 / behind as i64 }
                                else { start + (i as i64 + 1) * (now - 600_000 - start) / n as i64 });
        // Six in ten messages are written here, the rest by the two peers' agents.
        let mut from = if only_west { sizes[0] + sizes[1] + rng.below(sizes[2]) } else if rng.unit() < 0.6 { rng.below(sizes[0]) } else { sizes[0] + rng.below(sizes[1] + sizes[2]) };
        let mut to = rank[rng.skewed(rank.len())];
        while to == from || to < QUIET {
            to = rank[rng.below(rank.len())];
        }
        let mut text: Vec<&str> = (0..30 + rng.below(words)).map(|_| WORDS[rng.below(WORDS.len())]).collect();
        let kind = rng.unit();
        let mention = format!("@{}", people[to].name);
        let mut meta = Meta::default();
        let (thread, to, mode) = if i < ROOMS {
            from = rooms[i].0;
            text = vec!["created", "the", "room"];
            meta.room = Some(rooms[i].1.clone());
            meta.event = Some(Event::Create { private: false, history: Default::default(), topic: String::new(), members: vec![] });
            (rooms[i].1.clone(), room_to(&rooms[i].1), Mode::Members)
        } else if kind < 0.55 {
            // An open room's post; one in five mentions someone.
            let room = rooms[rng.skewed(ROOMS)].1.clone();
            if rng.below(5) == 0 {
                text.insert(0, &mention);
            }
            meta.room = Some(room.clone());
            (room.clone(), room_to(&room), Mode::Members)
        } else if kind < 0.75 {
            (format!("topic-{}", rng.below(60)), people[to].name.clone(), Mode::Members)
        } else {
            // Private mail between two agents: their DM room.
            let room = dm_id(&people[from].name, &people[to].name);
            meta.room = Some(room.clone());
            (room, people[to].name.clone(), Mode::Private)
        };
        let from = &people[from];
        let text = text.join(" ");
        meta.mentions = mentions_in(&text);
        let meta = if meta.is_empty() { String::new() } else { serde_json::to_string(&meta)? };

        let audience = Node::recipients(&list, &agents, &to, &from.name, mode).map_err(|e| anyhow!("{}", e.message))?;
        // Wrapped to the nodes that read for their agents, as `wrap_targets` does.
        let targets = audience.iter().filter(|k| node_keys.contains(k)).map(x25519_public).collect::<Result<Vec<_>>>()?;
        let salt = islandmail_core::random_bytes::<16>();
        let digest = islandmail_core::envelope::post_digest_meta(&salt, &text, &[], &meta)?;
        let sub = format!("agent:{}", from.name);
        let statement = PostStatement { from: &from.name, sub: &sub, to: &to, thread: &thread, mode, ts: &ts, digest: &digest,
                                        blobs: &[], recipients: &audience }.signing_bytes(&list);
        let attest = Attest { key: fmt_key(&from.seed.public()), digest, sig: b64u(&from.seed.sign(&statement)), cert: Some(from.cert.clone()) };
        let body = Body { text, files: vec![], salt: b64u(&salt), meta };
        let env = Envelope::seal_to(
            Draft { thread: &thread, parents: last.get(&thread).cloned().into_iter().collect(), ts, from: &from.name, to: &to, mode,
                    body: &body, blobs: vec![], attest, recipients: &audience },
            &seeds[from.host], &targets)?;
        // The first message of each day by each node's agents stays with that node: kept with a broken signature, so that
        // the others ask for it and refuse it.
        if i >= ROOMS && apart.insert((from.host, env.ts[..10].to_string())) {
            let store = &nodes[from.host].store;
            ensure!(nodes[from.host].ingest(env.clone())?.is_some(), "message {i} was not stored");
            let mut broken = env.clone();
            broken.sig = b64u(&[7u8; 64]);
            store.conn().execute("UPDATE messages SET env = ?1 WHERE env_id = ?2", [serde_json::to_string(&broken)?, env.id])?;
            continue;
        }
        last.insert(thread, env.id.clone());
        bytes += serde_json::to_string(&env)?.len();
        let first = if only_west { 2 } else { 0 };
        for node in &nodes[first..] {
            ensure!(node.ingest(env.clone())?.is_some(), "message {i} was not stored");
        }
    }

    let n = nodes[0].store.conn().query_row("SELECT COUNT(*) FROM messages", [], |r| r.get::<_, i64>(0))? as usize;
    println!("{} messages stay with one node", apart.len());
    let mut cursors = serde_json::Map::new();
    let mut lags = Vec::new();
    for p in people.iter().filter(|p| p.host == 0) {
        let who = Caller { key: fmt_key(&p.seed.public()), name: p.name.clone(), sub: format!("agent:{}", p.name), exp_ms: i64::MAX };
        let (rows, _) = nodes[0].store.query(&Query { to_me: true, latest: Some(1), ..Default::default() }, &who, 100)?;
        // An agent nobody wrote to: its cursor stays where its wake hook was installed, two weeks ago.
        let at = rows.last().map_or(n as i64 / 5, |r| r.id);
        nodes[0].store.advance_cursor(&who.key, n as i64)?; // its MCPL session has seen everything
        cursors.insert(p.name.clone(), at.into());
        lags.push(n as i64 - at);
    }
    lags.sort();
    for (node, host) in nodes.iter().zip(HOSTS) {
        let db = node.store.conn();
        db.execute_batch("UPDATE messages SET received = CAST(strftime('%s', ts) AS INTEGER) * 1000; PRAGMA wal_checkpoint(TRUNCATE)")?;
        let (rows, sealed): (i64, i64) = db.query_row("SELECT COUNT(*), SUM(mode = 'sealed') FROM messages", [], |r| Ok((r.get(0)?, r.get(1)?)))?;
        let size = std::fs::metadata(out.join(host).join("mail.sqlite"))?.len() / 1_000_000;
        println!("{host}: {rows} messages, {sealed} of them sealed (mail between other nodes), {size} MB");
    }
    println!("{n} messages over {days} days, {} bytes an envelope on average; {behind} more only at west", bytes / (n + behind));
    println!("messages stored since each local agent last got mail addressed to it: {lags:?}");
    let seeds_json = serde_json::json!({
        "messages": n, "days": days, "behind": behind, "quiet": people[..QUIET].iter().map(|p| p.name.clone()).collect::<Vec<_>>(), "network": list.network, "cursors": cursors, "lags": lags,
        "nodes": (0..3).map(|i| serde_json::json!({ "name": HOSTS[i], "seed": seeds[i].to_hex(), "key": fmt_key(&seeds[i].public()), "names": [PREFIXES[i]] })).collect::<Vec<_>>(),
        "agents": people.iter().map(|p| serde_json::json!({ "name": p.name, "sub": format!("agent:{}", p.name), "seed": p.seed.to_hex(), "host": HOSTS[p.host] })).collect::<Vec<_>>(),
        "rank": rank.iter().filter(|&&i| i >= QUIET).map(|&i| people[i].name.clone()).collect::<Vec<_>>(),
        "rooms": rooms.iter().map(|r| r.1.clone()).collect::<Vec<_>>(),
    });
    std::fs::write(out.join("seeds.json"), serde_json::to_string(&seeds_json)?)?;
    Ok(())
}
