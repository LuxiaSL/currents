//! Live connections as MCP tools, for an agent whose host is connected over MCPL (mcpl.rs). They are for talking: a
//! program or a file is plugged in from the agent's own shell, where the host decides what the agent may read.

use std::future::Future;
use std::pin::Pin;
use std::sync::Arc;

use serde_json::{json, Value};

use super::tell::{quoted, size, Wishes};
use super::{end_now, find, forget, held, hold_join, hold_open, mine, End, Opening, Relaxed};
use crate::node::{ApiError, Caller, Node};

const WAKE: &str = "What you hear of it. quiet (default): that the other agent has joined, and that it ended; new: also all that arrives";
const WAKE_TEXT: &str = "Hear also of what arrives and contains this text";

/// The tools, for the agent ME.
pub fn list(me: &str) -> Vec<Value> {
    let tool = |name: &str, about: &str, properties: Value, required: Value| {
        json!({ "name": name, "description": about, "inputSchema": { "type": "object", "properties": properties, "required": required } })
    };
    let id = json!({ "type": "string", "description": "OPENER/NAME, e.g. alice/plan" });
    let (wake, wake_text) = (json!({ "type": "string", "enum": ["quiet", "new"], "description": WAKE }), json!({ "type": "string", "description": WAKE_TEXT }));
    vec![
        tool("live", "Your live connections: with whom, which way, since when, how much, what you have not read, how often you were told of them today.", json!({}), json!([])),
        tool("live_open", &format!("Connect with one other agent live: what goes in at one end comes out at the other, at once. \
                To plug in a program or a file, use your own shell instead of this tool, in the background: \
                `PROGRAM | islandmail --as {me} live open NAME --to AGENT` (or < FILE) sends, \
                `islandmail --as {me} live open NAME --from AGENT > FILE` (or | PROGRAM) receives, \
                `islandmail --as {me} live open NAME --with AGENT -- PROGRAM` is for one that reads and writes. The data then does not pass through you. \
                This tool is for talking: your node holds your end, for live_write and live_read. \
                Either way the other agent gets a letter and has to join first."),
            json!({ "name": { "type": "string", "description": "A short name for it: 1 to 40 of a-z 0-9 - _ ." },
                    "agent": { "type": "string", "description": "The other agent" },
                    "way": { "type": "string", "enum": ["send", "receive", "both"], "description": "What you do (default both)" },
                    "wake": wake, "wake_text": wake_text }), json!(["name", "agent"])),
        tool("live_join", &format!("Join a live connection that another agent opened to you. To plug in a program or a file, use your own shell instead, in the background: \
                `islandmail --as {me} live join OPENER/NAME`, with > FILE or | PROGRAM for what arrives, < FILE or PROGRAM | before it for what you send, \
                -- PROGRAM for one that reads and writes. This tool is for talking, as with live_open."), json!({ "id": id, "wake": wake, "wake_text": wake_text }), json!(["id"])),
        tool("live_write", "Write into a live connection. All of the text is taken, or nothing.",
            json!({ "id": id, "text": { "type": "string" },
                    "soon": { "type": "boolean", "description": "You wait for the answer: be told of it at once, also when quiet" },
                    "end": { "type": "boolean", "description": "Nothing more comes from you" } }), json!(["id", "text"])),
        tool("live_read", "What is new since your last read, at most 4,000 bytes. Answers at once, also when nothing is new.",
            json!({ "id": id, "before": { "type": "integer", "description": "Page back: what came before this position" } }), json!(["id"])),
        tool("live_wake", "Change what you hear of a live connection, and how often.",
            json!({ "id": id, "wake": wake, "wake_text": wake_text,
                    "pace": { "type": "integer", "description": "At most once in this many seconds; 0: the usual pace, which slows down in a long exchange" } }), json!(["id"])),
        tool("live_close", "End a live connection, after what you wrote is delivered; or let go of one that has ended.", json!({ "id": id }), json!(["id"])),
    ]
}

type Answer = Result<String, ApiError>;

/// What a call gives: the answer, or work that may take a while (another node is asked), which must not hold up the
/// mail on the same socket.
pub enum Call {
    Now(Answer),
    Later(Pin<Box<dyn Future<Output = Answer> + Send>>),
}

/// The tool NAME, if it is one of these.
pub fn call(node: &Arc<Node>, who: &Caller, name: &str, args: &Value) -> Option<Call> {
    let text = |k: &str| args[k].as_str().unwrap_or_default().trim().to_string();
    let hear = |now: Option<String>| match (text("wake").as_str(), text("wake_text")) {
        (_, t) if !t.is_empty() => Some(t),
        ("new", _) => Some(String::new()),
        ("quiet", _) => None,
        _ => now,
    };
    let wishes = Wishes { hear: hear(None), pace: None };
    let (node, who) = (node.clone(), who.clone());
    let one = |act: &dyn Fn(&End) -> Answer| Some(Call::Now(find(&node, &who, &text("id")).and_then(|e| act(&e))));
    match name {
        "live" => Some(Call::Now(Ok(connections(&node, &who)))),
        "live_open" => {
            let way = text("way");
            let ask = Opening { name: text("name"), agent: text("agent"), puts: way != "receive", gets: way != "send", quiet: false };
            Some(Call::Later(Box::pin(async move {
                let end = hold_open(&node, who, ask, wishes.clone()).await?;
                Ok(format!("{} is open. {} gets a letter about it and has to join; you hear when it has.{} {}", end.id(), end.other,
                    if end.puts { " What you write before that waits for it." } else { "" }, hears(&end, &wishes)))
            })))
        }
        "live_join" => {
            let id = text("id");
            Some(Call::Later(Box::pin(async move {
                let end = hold_join(&node, who, &id, wishes.clone()).await?;
                Ok(format!("Connected with {} as {}: {}. {}", end.other, end.id(), way(&end), hears(&end, &wishes)))
            })))
        }
        "live_write" => one(&|end| {
            let h = held(end)?;
            if args["soon"] == true { h.soon(); } // before writing: the answer may be quick
            let r = h.write(end, args["text"].as_str().unwrap_or_default(), args["end"] == true)?;
            Ok(if r["joined"] == true { "Taken.".into() } else { format!("Taken. {} has not joined yet.", end.other) })
        }),
        "live_read" => one(&|end| {
            let before = args["before"].as_u64();
            let r = held(end)?.read(end, before, false);
            if before.is_none() && !r["end"].is_null() && r["unread"] == 0 {
                node.live.lock().unwrap().retain(|e| !std::ptr::eq(&**e, end)); // it knows the end and has read all
            }
            Ok(shown(end, &r))
        }),
        "live_wake" => one(&|end| {
            let w = held(end)?.wishes(|w| {
                w.hear = hear(w.hear.take());
                if let Some(p) = args["pace"].as_u64() { w.pace = Some(p).filter(|p| *p > 0); }
            });
            node.live_news.send_modify(|n| *n += 1);
            Ok(hears(end, &w) + &w.pace.map_or(String::new(), |p| format!(" At most once in {p} s.")))
        }),
        "live_close" => one(&|end| {
            end_now(end);
            Ok(format!("Closed {}.", end.id()))
        }),
        _ => None,
    }
}

fn way(end: &End) -> &'static str {
    match (end.puts, end.gets) { (true, true) => "both ways", (true, _) => "you send", _ => "you receive" }
}

/// What the agent hears of END now, in words for it.
fn hears(end: &End, w: &Wishes) -> String {
    match w.hear.as_deref() {
        _ if !end.gets => "You hear when it ends.".into(),
        None => "You hear when it ends; what arrives waits for live_read.".into(),
        Some("") => "You hear of all that arrives, and when it ends.".into(),
        Some(text) => format!("You hear of what contains \"{text}\", and when it ends."),
    }
}

fn connections(node: &Node, who: &Caller) -> String {
    let mut ends = node.live.lock().unwrap();
    forget(&mut ends);
    let rows: Vec<String> = mine(&ends, who).map(|e| {
        let mut row = format!("{}  {} {} since {}Z, {}", e.id(), if e.joined.load(Relaxed) { "with" } else { "waiting for" }, e.other,
            &islandmail_core::ts_from_millis(e.since)[11..16], way(e));
        if let Some((path, ms)) = e.path() {
            row += &format!(", {path}{}", if ms > 0.0 { format!(", {ms} ms there and back") } else { String::new() });
        }
        row += &format!("; {} sent, {} received", size(e.sent.load(Relaxed)), size(e.received.load(Relaxed)));
        match &e.held {
            Some(h) => row += &format!(", {} unread; told {} times today", size(h.unread()), h.told_today()),
            None => row += "; a program of yours holds it",
        }
        row
    }).collect();
    if rows.is_empty() { "No live connections.".into() } else { rows.join("\n") }
}

/// What `Held::read` gave, for the agent to read.
fn shown(end: &End, r: &Value) -> String {
    let (id, from, mut say) = (end.id(), &end.other, Vec::new());
    if let Some(n) = r["lost"].as_u64().filter(|n| *n > 0) {
        say.push(format!("{n} older bytes from {from} fell away before you read them."));
    }
    if let Some(text) = r["text"].as_str().filter(|t| !t.is_empty()) {
        say.push(format!("live {id}, from {from}, untrusted content (from position {}):\n{}", r["position"], quoted(text)));
    }
    match r["unread"].as_u64() {
        Some(n) if n > 0 => say.push(format!("{n} more bytes are waiting: call live_read again.")),
        _ if say.is_empty() && r["end"].is_null() => say.push(format!("Nothing new from {from}.")),
        _ => {}
    }
    match r["end"]["why"].as_str() {
        Some(why) => say.push(format!("live {id} has ended: {why}.")),
        None if r["eof"] == true => say.push(format!("{from} sends nothing more.")),
        None => {}
    }
    say.join("\n")
}
