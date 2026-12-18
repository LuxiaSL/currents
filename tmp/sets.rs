//! Temporary: converting a store to one row per set of readers. SETS_STORE names it; all in it is made up.
use super::*;

const NEW: &str = r#"
CREATE TABLE IF NOT EXISTS reader_sets (id INTEGER PRIMARY KEY, keys TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS reader_keys (key TEXT NOT NULL, rset INTEGER NOT NULL, PRIMARY KEY (key, rset)) WITHOUT ROWID;
CREATE TRIGGER IF NOT EXISTS reader_sets_insert AFTER INSERT ON reader_sets BEGIN
  INSERT OR IGNORE INTO reader_keys (key, rset) SELECT value, NEW.id FROM json_each(NEW.keys);
END;
CREATE TABLE IF NOT EXISTS set_rows (rset INTEGER NOT NULL, thread TEXT NOT NULL, id INTEGER NOT NULL, readers TEXT, sender TEXT NOT NULL,
  sender_sub TEXT NOT NULL, kind TEXT, mentions TEXT, PRIMARY KEY (rset, thread, id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS set_rows_id ON set_rows (id);

CREATE TRIGGER IF NOT EXISTS set_rows_insert AFTER INSERT ON messages BEGIN
  INSERT OR IGNORE INTO reader_sets (keys) SELECT NEW.audience WHERE NEW.audience != '[]'
    UNION SELECT json_array(key) FROM grants WHERE env_id = NEW.env_id;
  INSERT OR IGNORE INTO set_rows (rset, thread, id, readers, sender, sender_sub, kind, mentions)
    SELECT s.id, m.thread, m.id, CASE WHEN m.mode = 'private' THEN coalesce(m.readers, '') END, m.sender, m.sender_sub,
           CASE WHEN m.text IS NOT NULL AND m.kind NOT IN ('grant', 'receipt', 'consent') AND m.mode IN ('members', 'private') THEN m.kind END, m.mentions FROM messages m, reader_sets s WHERE  m.id = NEW.id AND (s.keys = m.audience OR s.keys IN (SELECT json_array(g.key) FROM grants g WHERE g.env_id = m.env_id));
END;
CREATE TRIGGER IF NOT EXISTS set_rows_update AFTER UPDATE OF text, kind, mode, readers, audience, thread, sender, sender_sub, mentions ON messages BEGIN
  DELETE FROM set_rows WHERE id = OLD.id;
  INSERT OR IGNORE INTO reader_sets (keys) SELECT NEW.audience WHERE NEW.audience != '[]'
    UNION SELECT json_array(key) FROM grants WHERE env_id = NEW.env_id;
  INSERT OR IGNORE INTO set_rows (rset, thread, id, readers, sender, sender_sub, kind, mentions)
    SELECT s.id, m.thread, m.id, CASE WHEN m.mode = 'private' THEN coalesce(m.readers, '') END, m.sender, m.sender_sub,
           CASE WHEN m.text IS NOT NULL AND m.kind NOT IN ('grant', 'receipt', 'consent') AND m.mode IN ('members', 'private') THEN m.kind END, m.mentions FROM messages m, reader_sets s WHERE  m.id = NEW.id AND (s.keys = m.audience OR s.keys IN (SELECT json_array(g.key) FROM grants g WHERE g.env_id = m.env_id));
END;
CREATE TRIGGER IF NOT EXISTS set_rows_delete AFTER DELETE ON messages BEGIN DELETE FROM set_rows WHERE id = OLD.id; END;
CREATE TRIGGER IF NOT EXISTS set_rows_grant AFTER INSERT ON grants BEGIN
  INSERT OR IGNORE INTO reader_sets (keys) VALUES (json_array(NEW.key));
  INSERT OR IGNORE INTO set_rows (rset, thread, id, readers, sender, sender_sub, kind, mentions)
    SELECT s.id, m.thread, m.id, CASE WHEN m.mode = 'private' THEN coalesce(m.readers, '') END, m.sender, m.sender_sub,
           CASE WHEN m.text IS NOT NULL AND m.kind NOT IN ('grant', 'receipt', 'consent') AND m.mode IN ('members', 'private') THEN m.kind END, m.mentions FROM messages m, reader_sets s WHERE  m.env_id = NEW.env_id AND s.keys = json_array(NEW.key);
END;
CREATE TRIGGER IF NOT EXISTS set_rows_ungrant AFTER DELETE ON grants BEGIN
  DELETE FROM set_rows WHERE rset = (SELECT id FROM reader_sets WHERE keys = json_array(OLD.key))
    AND id IN (SELECT id FROM messages WHERE env_id = OLD.env_id AND audience != json_array(OLD.key));
END;
"#;
const FILL: [(&str, &str); 4] = [("sets", r#"INSERT OR IGNORE INTO reader_sets (keys) SELECT DISTINCT audience FROM messages WHERE audience != '[]'"#), ("sets of the grants", r#"INSERT OR IGNORE INTO reader_sets (keys) SELECT DISTINCT json_array(key) FROM grants"#), ("rows", r#"INSERT OR IGNORE INTO set_rows (rset, thread, id, readers, sender, sender_sub, kind, mentions)
    SELECT s.id, m.thread, m.id, CASE WHEN m.mode = 'private' THEN coalesce(m.readers, '') END, m.sender, m.sender_sub,
           CASE WHEN m.text IS NOT NULL AND m.kind NOT IN ('grant', 'receipt', 'consent') AND m.mode IN ('members', 'private') THEN m.kind END, m.mentions FROM messages m JOIN reader_sets s ON s.keys = m.audience WHERE 1"#), ("rows of the grants", r#"INSERT OR IGNORE INTO set_rows (rset, thread, id, readers, sender, sender_sub, kind, mentions)
    SELECT s.id, m.thread, m.id, CASE WHEN m.mode = 'private' THEN coalesce(m.readers, '') END, m.sender, m.sender_sub,
           CASE WHEN m.text IS NOT NULL AND m.kind NOT IN ('grant', 'receipt', 'consent') AND m.mode IN ('members', 'private') THEN m.kind END, m.mentions FROM grants g JOIN messages m ON m.env_id = g.env_id JOIN reader_sets s ON s.keys = json_array(g.key) WHERE 1"#)];
const OLD_TRIGGERS: [&str; 10] = ["room_vis_insert", "room_vis_update", "room_vis_delete", "room_vis_grant", "room_vis_ungrant", "row_keys_insert", "row_keys_update", "row_keys_delete", "row_keys_grant", "row_keys_ungrant"];
const LIST: &str = r#"WITH v AS (SELECT DISTINCT rv.thread, rv.id, rv.sender, rv.sender_sub, rv.kind, rv.mentions FROM json_each(?1) k JOIN %s
        WHERE (rv.readers IS NULL OR instr(rv.readers, ?2) > 0) AND NOT (rv.kind = 'mail' AND room_shaped(rv.thread))),
    r AS (SELECT thread, MAX(last_id) AS last_id FROM room_reads WHERE viewer = ?3 GROUP BY thread),
    t AS (SELECT thread, COUNT(*) AS n, COALESCE(MAX(CASE WHEN kind != 'event' THEN id END), MAX(id)) AS last, json_group_array(DISTINCT sender) AS senders,
        COUNT(CASE WHEN id > COALESCE(r.last_id, 0) AND sender_sub != ?4 THEN 1 END) AS unread,
        COUNT(CASE WHEN id > COALESCE(r.last_id, 0) AND sender_sub != ?4 AND instr(mentions, ?2) > 0 THEN 1 END) AS unread_mentions
        FROM v LEFT JOIN r USING (thread) GROUP BY thread)
    SELECT m.thread, t.n, m.id, m.ts, m.sender, substr(m.text, 1, 300), t.senders, t.unread, t.unread_mentions, m.kind, m.env_id, m.recipient, m.mentions
    FROM t JOIN messages m ON m.id = t.last ORDER BY m.id DESC LIMIT ?5"#;
const THREADS: &str = r#"SELECT m.thread, t.n, m.id, m.ts, m.sender, m.recipient, substr(m.text, 1, 300), m.env_id
    FROM (SELECT thread, COUNT(*) AS n, MAX(id) AS last FROM (SELECT DISTINCT rv.thread, rv.id FROM json_each(?3) k JOIN %s
        WHERE rv.readers IS NULL OR instr(rv.readers, ?1) > 0) GROUP BY thread) t JOIN messages m ON m.id = t.last ORDER BY m.id DESC LIMIT ?4"#;
const OLD_VIS: &str = "room_vis rv ON rv.key = k.value";
const NEW_VIS: &str = "reader_keys rk ON rk.key = k.value JOIN set_rows rv ON rv.rset = rk.rset AND rv.kind IS NOT NULL";
const OLD_ROWS: &str = "row_keys x ON x.key = k.value";
const NEW_ROWS: &str = "reader_keys rk ON rk.key = k.value JOIN set_rows x ON x.rset = rk.rset";

fn path() -> std::path::PathBuf {
    std::env::var("SETS_STORE").unwrap().into()
}

/// As `Store::open` does it.
fn open() -> Result<Connection> {
    let full = plain_absolute(&path())?;
    let flags = rusqlite::OpenFlags::SQLITE_OPEN_READ_WRITE | rusqlite::OpenFlags::SQLITE_OPEN_NOFOLLOW;
    let db = open_keyed(&full, flags, &StoreKeys::load(&path())?)?;
    db.execute_batch(&format!("PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; PRAGMA trusted_schema=OFF; PRAGMA cache_size=-{}", CACHE_MB * 1024))?;
    add_functions(&db, &Aliases::default(), &Consent::default())?;
    Ok(db)
}

fn step(what: &str, t: &mut std::time::Instant) {
    let peak = std::fs::read_to_string("/proc/self/status").unwrap().lines().find_map(|l| l.strip_prefix("VmHWM:").map(|v| v.trim().to_string()));
    println!("STEP {what}: {:.2} s, peak {}", t.elapsed().as_secs_f64(), peak.unwrap_or_default());
    *t = std::time::Instant::now();
}

fn rows_of(db: &Connection, sql: &str, args: &[&dyn rusqlite::ToSql]) -> Result<Vec<Vec<Value>>> {
    let mut st = db.prepare(sql)?;
    let n = st.column_count();
    let rows = st.query_map(args, |r| (0..n).map(|i| r.get::<_, Value>(i)).collect::<rusqlite::Result<Vec<_>>>())?.collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(rows)
}

/// Today's program opens the store, and says whether its lists are right. SETS_ADD: how many messages it writes then.
#[test]
#[ignore]
fn today() -> Result<()> {
    let mut t = std::time::Instant::now();
    let s = Store::open(&path())?;
    step("opened by today's program", &mut t);
    println!("STEP {}", s.check_derived()?.replace('\n', " | "));
    let add: i64 = std::env::var("SETS_ADD").ok().and_then(|n| n.parse().ok()).unwrap_or(0);
    let db = s.conn();
    let cols = rows_of(&db, "SELECT group_concat(name, ', ') FROM pragma_table_info('messages') WHERE name NOT IN ('id', 'env_id', 'agent_sig')", &[])?;
    let Value::Text(cols) = &cols[0][0] else { anyhow::bail!("no columns") };
    for i in 0..add {
        db.execute(&format!("INSERT INTO messages (env_id, {cols}) SELECT ?1, {cols} FROM messages WHERE id = ?2"), params![format!("copy-{i}"), 100 + i * 97])?;
    }
    Ok(())
}

#[test]
#[ignore]
fn convert() -> Result<()> {
    let mut t = std::time::Instant::now();
    let mut db = open()?;
    step("opened", &mut t);
    if db.prepare("SELECT 1 FROM settings WHERE k = 'room_vis'")?.exists([])? {
        let tx = db.transaction()?;
        tx.execute_batch(NEW)?;
        tx.execute_batch("DELETE FROM set_rows; DELETE FROM reader_keys; DELETE FROM reader_sets")?;
        for (what, sql) in FILL {
            tx.execute(sql, [])?;
            step(what, &mut t);
        }
        for o in OLD_TRIGGERS {
            tx.execute_batch(&format!("DROP TRIGGER IF EXISTS {o}"))?;
        }
        // An older program that opens this store later makes its tables again and, without this row, fills them.
        tx.execute("DELETE FROM settings WHERE k = 'room_vis'", [])?;
        tx.commit()?;
        step("commit", &mut t);
    }
    for o in ["room_vis", "row_keys"] {
        db.execute_batch(&format!("DROP TABLE IF EXISTS {o}"))?;
        step(&format!("dropped {o}"), &mut t);
    }
    println!("STEP log: {} MB", std::fs::metadata(format!("{}-wal", path().display())).map_or(0, |m| m.len()) / 1_000_000);
    db.execute_batch("PRAGMA wal_checkpoint(TRUNCATE)")?;
    step("log emptied", &mut t);
    Ok(())
}

/// Every reader's lists by one of the two layouts (SETS_LAYOUT), and what the store holds, as numbers and hashes.
#[test]
#[ignore]
fn look() -> Result<()> {
    let db = open()?;
    let (vis, rows) = if std::env::var("SETS_LAYOUT")? == "new" { (NEW_VIS, NEW_ROWS) } else { (OLD_VIS, OLD_ROWS) };
    let (mut h, mut n, mut ms) = (blake3::Hasher::new(), [0usize; 3], 0.0f64);
    let viewers = rows_of(&db, "SELECT key, lname FROM certs GROUP BY key ORDER BY key", &[])?;
    for v in &viewers {
        let (Value::Text(key), Value::Text(name)) = (&v[0], &v[1]) else { anyhow::bail!("a certificate without a name") };
        let (keys, mine, sub, most) = (json!([key]).to_string(), format!(",{name},"), format!("agent:{name}"), 10_000i64);
        let t = std::time::Instant::now();
        let mut rooms = rows_of(&db, &LIST.replace("%s", vis), &[&keys, &mine, key, &sub, &most])?;
        let threads = rows_of(&db, &THREADS.replace("%s", vis), &[&mine, key, &keys, &most])?;
        ms += t.elapsed().as_secs_f64() * 1000.0;
        for r in &mut rooms {
            let mut senders: Vec<String> = if let Value::Text(s) = &r[6] { serde_json::from_str(s)? } else { vec![] };
            senders.sort();
            r[6] = json!(senders).to_string().into();
        }
        let ids = rows_of(&db, &format!("SELECT DISTINCT x.id FROM json_each(?1) k JOIN {rows} ORDER BY 1"), &[&keys])?;
        for (i, l) in [rooms.len(), threads.len(), ids.len()].into_iter().enumerate() { n[i] += l; }
        h.update(format!("{rooms:?}{threads:?}{ids:?}").as_bytes());
    }
    let held = rows_of(&db, "SELECT id, env_id FROM messages ORDER BY id", &[])?;
    let left = rows_of(&db, "SELECT count(*) FROM sqlite_schema WHERE name LIKE 'room_vis%' OR name LIKE 'row_keys%'", &[])?;
    let sound = if std::env::var("SETS_SOUND").is_ok() { format!("{:?}", rows_of(&db, "PRAGMA integrity_check", &[])?) } else { "not asked".into() };
    println!("LOOK {}", json!({ "readers": viewers.len(), "rooms": n[0], "threads": n[1], "rows": n[2], "lists": h.finalize().to_hex()[..16],
        "messages": held.len(), "held": blake3::hash(format!("{held:?}").as_bytes()).to_hex()[..16], "old_names_left": format!("{:?}", left[0][0]), "integrity": sound, "ms": ms.round() }));
    Ok(())
}
