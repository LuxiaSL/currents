//! Live connections: what one agent puts in at one end comes out at the other, both ways if they want.
//!
//! The opener names the other agent and the directions (its yes); that agent joins (its yes). Each agent's program
//! holds a WebSocket to its own node: binary frames are the bytes, text frames are notices (`note`). The two nodes
//! speak LIVE_ALPN, one QUIC connection for each live connection, so a stream shares no flow control, no lock and no
//! store write with mail: a head each way (`Ask`, `Answer`), then the bytes. A node speaks only for agents it is a
//! home of, as with mail, and both agents' standing is checked again whenever trust changes. Nothing is stored: a node
//! that restarts ends its live connections.

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering::Relaxed};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use anyhow::{ensure, Result};
use axum::extract::ws::{Message, WebSocket, WebSocketUpgrade};
use axum::extract::{RawQuery, State};
use axum::response::Response;
use bytes::Bytes;
use futures::{SinkExt, StreamExt};
use iroh::endpoint::{Connection, ConnectionError, RecvStream, SendStream};
use iroh::protocol::{AcceptError, ProtocolHandler};
use islandmail_core::addr::{norm, same};
use islandmail_core::keys::{fmt_key, PublicKey};
use islandmail_core::now_millis;
use serde::{de::DeserializeOwned, Deserialize, Serialize};
use serde_json::{json, Value};
use tokio::sync::{oneshot, Notify};
use tokio::time::timeout;

use crate::api::{blocking, json_resp, params, AppState};
use crate::node::{ApiError, Caller, Node};

pub const LIVE_ALPN: &[u8] = b"islandmail/live/1";
const MAX_HEAD: usize = 4096;
/// Bytes read from a stream at once, and the most one WebSocket frame from a program may carry is four of these.
const CHUNK: usize = 64 * 1024;
/// Ends a node holds at once, and one agent.
const MAX_ENDS: usize = 64;
const MAX_ENDS_PER_AGENT: usize = 8;
const HEAD_WAIT: Duration = Duration::from_secs(10);
const DIAL_WAIT: Duration = Duration::from_secs(20);

/// Close codes. The other node's words are never shown to an agent, only what this node makes of its code (`told`).
const FINISHED: u32 = 0;
const ENDED: u32 = 1;
const NOT_TRUSTED: u32 = 403;

/// The joining node's request: WHO, one of its agents, joins the connection NAME that OPENER opened.
#[derive(Serialize, Deserialize)]
struct Ask {
    network: String,
    who: String,
    opener: String,
    name: String,
}

/// The opener's node's answer: what the joining agent may do, or why not.
#[derive(Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Answer {
    Yes { reads: bool, writes: bool },
    No(String),
}

/// One agent's end of a live connection on this node.
pub struct End {
    who: Caller,
    opener: String,
    name: String,
    /// The agent at the other end, and what this one does: puts bytes in, gets the other's.
    other: String,
    puts: bool,
    gets: bool,
    since: i64,
    joined: AtomicBool,
    sent: AtomicU64,
    received: AtomicU64,
    /// Where the opener waits for the one join it allows.
    slot: Mutex<Option<oneshot::Sender<Line>>>,
    stop: Notify,
}

impl End {
    fn opened_here(&self) -> bool {
        same(&self.opener, &self.who.name)
    }

    fn id(&self) -> String {
        format!("{}/{}", self.opener, self.name)
    }
}

/// An end's place in the node's list, for as long as it lasts.
struct Seat {
    node: Arc<Node>,
    end: Arc<End>,
}

impl Seat {
    fn take(node: &Arc<Node>, end: End) -> Result<Seat, ApiError> {
        let end = Arc::new(end);
        let mut ends = node.live.lock().unwrap();
        if ends.iter().any(|e| e.who.sub == end.who.sub && same(&e.who.name, &end.who.name) && same(&e.opener, &end.opener) && e.name == end.name) {
            return Err(ApiError::new(409, format!("you already have {} open", end.id())));
        }
        if ends.iter().filter(|e| e.who.sub == end.who.sub).count() >= MAX_ENDS_PER_AGENT {
            return Err(ApiError::new(429, format!("at most {MAX_ENDS_PER_AGENT} live connections per agent")));
        }
        if ends.len() >= MAX_ENDS {
            return Err(ApiError::new(503, "this node holds as many live connections as it can; try again later"));
        }
        ends.push(end.clone());
        Ok(Seat { node: node.clone(), end })
    }

    /// Whether both agents still stand: this one here, the other on the node PEER.
    fn stands(&self, peer: Option<&PublicKey>) -> bool {
        let me = self.node.me();
        let agents = self.node.agents();
        agents.iter().any(|a| same(&a.name, &self.end.who.name) && a.sub == self.end.who.sub
                              && fmt_key(&a.key) == self.end.who.key && (a.pinned || a.homes.contains(&me)))
            && peer.is_none_or(|p| at_home(&self.node, &self.end.other, p))
    }
}

impl Drop for Seat {
    fn drop(&mut self) {
        self.node.live.lock().unwrap().retain(|e| !Arc::ptr_eq(e, &self.end));
    }
}

/// Whether PEER is a home of the agent NAME: a node this host trusts that certifies it.
fn at_home(node: &Node, name: &str, peer: &PublicKey) -> bool {
    node.agents().iter().any(|a| same(&a.name, name) && a.homes.contains(peer))
}

/// The QUIC side of a joined connection; dropping it closes the connection.
struct Line {
    conn: Connection,
    send: SendStream,
    recv: RecvStream,
}

impl Drop for Line {
    fn drop(&mut self) {
        self.conn.close(ENDED.into(), b"");
    }
}

async fn write_head(send: &mut SendStream, head: &impl Serialize) -> Result<()> {
    let bytes = serde_json::to_vec(head)?;
    ensure!(bytes.len() <= MAX_HEAD, "head is too long");
    send.write_all(&(bytes.len() as u16).to_be_bytes()).await?;
    send.write_all(&bytes).await?;
    Ok(())
}

async fn read_head<T: DeserializeOwned>(recv: &mut RecvStream) -> Result<T> {
    let mut len = [0u8; 2];
    recv.read_exact(&mut len).await?;
    let len = u16::from_be_bytes(len) as usize;
    ensure!(len <= MAX_HEAD, "head is too long");
    let mut bytes = vec![0u8; len];
    recv.read_exact(&mut bytes).await?;
    Ok(serde_json::from_slice(&bytes)?)
}

/// LIVE_ALPN: a member node (`net::MemberGate`) asks to join one of its agents to a connection opened here.
#[derive(Debug, Clone)]
pub struct LiveProto {
    pub node: Arc<Node>,
}

impl LiveProto {
    /// The waiting opener ASK names, if it opened that connection to that agent and PEER is the agent's home. One
    /// answer for everything else, so asking tells nobody what is open.
    fn admit(&self, peer: &PublicKey, ask: &Ask) -> Result<(Arc<End>, oneshot::Sender<Line>), String> {
        let no = || format!("{} has no live connection \"{}\" open to {}", ask.opener, ask.name, ask.who);
        if ask.network != self.node.members.read().unwrap().network || !at_home(&self.node, &ask.who, peer) {
            return Err(no());
        }
        let ends = self.node.live.lock().unwrap();
        let end = ends.iter().find(|e| e.opened_here() && same(&e.opener, &ask.opener) && e.name == ask.name && same(&e.other, &ask.who))
            .ok_or_else(no)?;
        let slot = end.slot.lock().unwrap().take().ok_or_else(no)?;
        Ok((end.clone(), slot))
    }

    async fn greet(&self, conn: &Connection) -> Result<()> {
        let peer = *conn.remote_id().as_bytes();
        let (mut send, mut recv) = conn.accept_bi().await?;
        let ask: Ask = read_head(&mut recv).await?;
        let (end, slot) = match self.admit(&peer, &ask) {
            Ok(x) => x,
            Err(why) => return write_head(&mut send, &Answer::No(why)).await,
        };
        if let Err(e) = write_head(&mut send, &Answer::Yes { reads: end.puts, writes: end.gets }).await {
            *end.slot.lock().unwrap() = Some(slot); // it never heard the yes: the next try may join
            return Err(e);
        }
        drop(slot.send(Line { conn: conn.clone(), send, recv })); // an opener that just left drops the line, which closes it
        Ok(())
    }
}

impl ProtocolHandler for LiveProto {
    async fn accept(&self, conn: Connection) -> Result<(), AcceptError> {
        match timeout(HEAD_WAIT, self.greet(&conn)).await {
            Ok(Ok(())) => { conn.closed().await; }
            Ok(Err(e)) => tracing::debug!("live request from {}: {e:#}", conn.remote_id().fmt_short()),
            Err(_) => conn.close(ENDED.into(), b"no request"),
        }
        Ok(())
    }
}

/// Joins WHO to OPENER's connection NAME at whichever of the opener's homes has it open: the line, that home, and what
/// WHO may do there.
async fn dial(node: &Node, who: &Caller, opener: &str, name: &str) -> Result<(Line, PublicKey, bool, bool), ApiError> {
    let mut homes: Vec<PublicKey> = node.agents().iter().filter(|a| same(&a.name, opener)).flat_map(|a| a.homes.clone()).collect();
    if homes.is_empty() {
        return Err(ApiError::new(404, format!("this node knows no agent {opener} on a node it trusts")));
    }
    homes.retain(|h| *h != node.me());
    if homes.is_empty() {
        return Err(ApiError::new(501, format!("{opener} is on this same node; live connections run between two nodes for now")));
    }
    let Some(dialer) = node.dialer.lock().unwrap().clone() else { return Err(ApiError::new(503, "the network is not up yet")) };
    let ask = Ask { network: node.members.read().unwrap().network.clone(), who: who.name.clone(), opener: opener.into(), name: name.into() };
    let mut why = ApiError::new(502, format!("{opener}'s node is not on this node's trust file"));
    for home in homes {
        let Some(entry) = node.members.read().unwrap().node_by_key(&home).cloned() else { continue };
        let attempt = async {
            let conn = dialer.connect(&entry, LIVE_ALPN).await?;
            let (mut send, mut recv) = conn.open_bi().await?;
            write_head(&mut send, &ask).await?;
            let answer: Answer = read_head(&mut recv).await?;
            anyhow::Ok((Line { conn, send, recv }, answer))
        };
        why = match timeout(DIAL_WAIT, attempt).await {
            Ok(Ok((line, Answer::Yes { reads, writes }))) => return Ok((line, home, reads, writes)),
            Ok(Ok((_, Answer::No(_)))) => ApiError::new(404, format!("{opener} has no live connection \"{name}\" open to {}", who.name)),
            Ok(Err(e)) => ApiError::new(502, format!("{opener}'s node {} did not take the connection: it is offline, or older than live connections ({e:#})", entry.name)),
            Err(_) => ApiError::new(504, format!("{opener}'s node {} did not answer within {} s", entry.name, DIAL_WAIT.as_secs())),
        };
    }
    Err(why)
}

fn note(v: Value) -> Message {
    Message::Text(v.to_string().into())
}

/// What the end of the connection means, as this node reads it: in words for the agent, and whether all went through.
fn told(e: &ConnectionError, other: &str) -> (String, bool) {
    match e {
        ConnectionError::ApplicationClosed(c) if c.error_code == FINISHED.into() => ("finished".into(), true),
        ConnectionError::ApplicationClosed(c) if c.error_code == NOT_TRUSTED.into() => (format!("{other}'s node no longer accepts it"), false),
        ConnectionError::ApplicationClosed(_) => (format!("{other} ended it"), false),
        _ => (format!("the connection to {other}'s node was lost"), false),
    }
}

/// Carries the bytes both ways until both sides are through, either agent leaves, or one of them loses its standing.
async fn carry(socket: WebSocket, mut line: Line, seat: Seat, peer: PublicKey) {
    let end = &seat.end;
    let mut trust = seat.node.trust.subscribe();
    let (mut sink, mut stream) = socket.split();
    end.joined.store(true, Relaxed);
    let hello = note(json!({ "joined": end.other, "puts": end.puts, "gets": end.gets }));
    if !seat.stands(Some(&peer)) || sink.send(hello).await.is_err() {
        return;
    }
    let arrived = line.send.stopped();
    if !end.puts {
        let _ = line.send.finish();
    }
    if !end.gets {
        let _ = line.recv.stop(ENDED.into());
    }
    let (send, recv, conn) = (&mut line.send, &mut line.recv, &line.conn);
    let (why, clean, code) = {
        // What this agent's program puts in; ends when the program leaves. A slow reader at the other end holds this
        // up, which holds the program up.
        let put = async {
            let mut open = end.puts;
            while let Some(Ok(m)) = stream.next().await {
                match m {
                    Message::Binary(b) if open => match send.write_all(&b).await {
                        Ok(()) => { end.sent.fetch_add(b.len() as u64, Relaxed); }
                        Err(_) => open = false, // `closed` below says why
                    },
                    Message::Text(_) if open => {
                        open = false;
                        let _ = send.finish();
                    }
                    Message::Close(_) => break,
                    _ => {}
                }
            }
        };
        // What the other agent puts in: whether it came to its end, or None when this agent's program left.
        let get = async {
            let mut buf = vec![0u8; CHUNK];
            let whole = loop {
                if !end.gets { break true; }
                match recv.read(&mut buf).await {
                    Ok(Some(n)) => {
                        end.received.fetch_add(n as u64, Relaxed);
                        sink.send(Message::Binary(Bytes::copy_from_slice(&buf[..n]))).await.ok()?;
                    }
                    Ok(None) => break true,
                    Err(_) => break false,
                }
            };
            if whole {
                sink.send(note(json!({ "eof": true }))).await.ok()?;
            }
            Some(whole)
        };
        let closed = conn.closed();
        tokio::pin!(put, get, arrived, closed);
        let left = || (format!("{} left", end.who.name), false, ENDED);
        // SENT: the other node has all of this side's bytes. GOT: the other side's are through (whole or cut off).
        // OVER: the connection closed, which may leave bytes that arrived before it to hand on.
        let (mut sent, mut waiting, mut got, mut over) = (false, true, None, None);
        loop {
            match (&over, got) {
                (None, Some(true)) if sent => break ("finished".to_string(), true, FINISHED),
                (Some((why, clean)), Some(whole)) => break (String::clone(why), *clean && whole, ENDED),
                _ => {}
            }
            tokio::select! {
                _ = &mut put => break left(),
                r = &mut arrived, if waiting => { waiting = false; sent = r.is_ok(); }
                r = &mut get, if got.is_none() => match r { Some(whole) => got = Some(whole), None => break left() },
                e = &mut closed, if over.is_none() => over = Some(told(&e, &end.other)),
                _ = end.stop.notified() => break (format!("{} closed it", end.who.name), false, ENDED),
                _ = trust.changed() => if !seat.stands(Some(&peer)) {
                    break ("one of the two agents is no longer accepted here".to_string(), false, NOT_TRUSTED);
                },
            }
        }
    };
    conn.close(code.into(), b"");
    let _ = sink.send(note(json!({ "end": why, "clean": clean }))).await;
    let _ = sink.close().await;
}

/// The opener's side until the other agent joins.
async fn wait(mut socket: WebSocket, seat: Seat, mut joined: oneshot::Receiver<Line>) {
    let mut trust = seat.node.trust.subscribe();
    if socket.send(note(json!({ "open": seat.end.id(), "to": seat.end.other }))).await.is_err() {
        return;
    }
    let line = loop {
        tokio::select! {
            l = &mut joined => match l { Ok(l) => break l, Err(_) => return },
            m = socket.recv() => if matches!(m, None | Some(Err(_)) | Some(Ok(Message::Close(_)))) { return },
            _ = seat.end.stop.notified() => {
                let _ = socket.send(note(json!({ "end": format!("{} closed it", seat.end.who.name), "clean": false }))).await;
                return;
            }
            _ = trust.changed() => if !seat.stands(None) { return },
        }
    };
    let peer = *line.conn.remote_id().as_bytes();
    carry(socket, line, seat, peer).await;
}

/// A connection's name: short, and plain to type in a command.
fn valid_name(name: &str) -> Result<String, ApiError> {
    let ok = (1..=40).contains(&name.len()) && name.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b"-_.".contains(&b));
    if ok { Ok(name.into()) } else { Err(ApiError::new(400, "a live connection's name is 1 to 40 of a-z 0-9 - _ .")) }
}

fn socket_only(ws: Result<WebSocketUpgrade, axum::extract::ws::rejection::WebSocketUpgradeRejection>) -> Result<WebSocketUpgrade, ApiError> {
    Ok(ws.map_err(|_| ApiError::new(426, "this is a WebSocket endpoint"))?.max_message_size(4 * CHUNK))
}

/// GET /api/live/open?name=&agent=&puts=1&gets=1: opens a live connection to one agent, tells it by mail, and waits.
pub async fn open(State(s): State<AppState>, who: Caller, RawQuery(raw): RawQuery,
                  ws: Result<WebSocketUpgrade, axum::extract::ws::rejection::WebSocketUpgradeRejection>) -> Result<Response, ApiError> {
    let ws = socket_only(ws)?;
    let p = params(&raw);
    let text = |k: &str| p.get(k).map(|v| v.trim().to_string()).unwrap_or_default();
    let (name, puts, gets) = (valid_name(&text("name"))?, text("puts") == "1", text("gets") == "1");
    if !puts && !gets {
        return Err(ApiError::new(400, "say who may do what: puts=1 (you send), gets=1 (you receive), or both"));
    }
    let other = s.node.agents().iter().find(|a| same(&a.name, &text("agent"))).map(|a| a.name.clone())
        .ok_or_else(|| ApiError::new(404, format!("this node knows no agent {}", text("agent"))))?;
    if same(&other, &who.name) {
        return Err(ApiError::new(400, "a live connection needs another agent"));
    }
    let (slot, joined) = oneshot::channel();
    let me = who.name.clone();
    let seat = Seat::take(&s.node, End {
        who: who.clone(), opener: norm(&me), name, other: other.clone(), puts, gets, since: now_millis(), joined: false.into(),
        sent: 0.into(), received: 0.into(), slot: Mutex::new(Some(slot)), stop: Notify::new(),
    })?;
    let id = seat.end.id();
    let can = match (puts, gets) {
        (true, true) => format!("you can read what {me} sends, and what you send reaches {me}"),
        (true, false) => format!("you can read what {me} sends; you cannot send"),
        _ => format!("what you send reaches {me}; nothing comes back"),
    };
    let mail = json!({ "to": other, "thread": "live", "text": format!(
        "{me} opened a live connection to you, {id}: {can}. It starts only if you join it:\n\nislandmail live join {id}") });
    blocking(&s.node, move |n| n.awaiting_kem(|n| n.post(&who, &mail)).map(|_| ())).await?;
    Ok(ws.on_upgrade(move |socket| wait(socket, seat, joined)))
}

/// GET /api/live/join?of=OPENER/NAME: joins a live connection another agent opened to the caller.
pub async fn join(State(s): State<AppState>, who: Caller, RawQuery(raw): RawQuery,
                  ws: Result<WebSocketUpgrade, axum::extract::ws::rejection::WebSocketUpgradeRejection>) -> Result<Response, ApiError> {
    let ws = socket_only(ws)?;
    let p = params(&raw);
    let (opener, name) = p.get("of").and_then(|v| v.trim().split_once('/')).ok_or_else(|| ApiError::new(400, "name it as OPENER/NAME"))?;
    let (opener, name) = (norm(opener), valid_name(name)?);
    let (line, peer, reads, writes) = dial(&s.node, &who, &opener, &name).await?;
    let seat = Seat::take(&s.node, End {
        who, other: opener.clone(), opener, name, puts: writes, gets: reads, since: now_millis(), joined: true.into(),
        sent: 0.into(), received: 0.into(), slot: Mutex::new(None), stop: Notify::new(),
    })?;
    Ok(ws.on_upgrade(move |socket| carry(socket, line, seat, peer)))
}

fn mine<'a>(ends: &'a [Arc<End>], who: &'a Caller) -> impl Iterator<Item = &'a Arc<End>> {
    ends.iter().filter(|e| e.who.sub == who.sub && same(&e.who.name, &who.name))
}

/// GET /api/live: the caller's own live connections.
pub async fn list(State(s): State<AppState>, who: Caller) -> Response {
    let ends = s.node.live.lock().unwrap();
    let rows: Vec<Value> = mine(&ends, &who).map(|e| json!({
        "id": e.id(), "with": e.other, "puts": e.puts, "gets": e.gets, "joined": e.joined.load(Relaxed), "since": e.since,
        "sent": e.sent.load(Relaxed), "received": e.received.load(Relaxed),
    })).collect();
    json_resp(json!({ "connections": rows }), 200)
}

/// POST /api/live/close?of=OPENER/NAME (or the NAME of one the caller opened): ends it now.
pub async fn close(State(s): State<AppState>, who: Caller, RawQuery(raw): RawQuery) -> Result<Response, ApiError> {
    let of = params(&raw).get("of").map(|v| norm(v)).unwrap_or_default();
    let id = if of.contains('/') { of } else { format!("{}/{of}", norm(&who.name)) };
    let ends = s.node.live.lock().unwrap();
    let end = mine(&ends, &who).find(|e| e.id() == id).ok_or_else(|| ApiError::new(404, format!("you have no live connection {id}")))?;
    end.stop.notify_one();
    Ok(json_resp(json!({ "closed": id }), 200))
}
