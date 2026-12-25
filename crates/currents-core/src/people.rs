//! What the people of one community sign so that they can find and write to each other. The community is the node of
//! whoever invites (its key is the community's id). It vouches with a `Pass` that a node key goes with certain names. A
//! member who wants to be found signs a `Card`: its name and a sentence. The inviting node puts the cards into one
//! list with a version and signs a `Head` over all of it, so anybody can hand the list on and nobody can change it. A
//! card alone lists nobody, and a list holds only cards their own nodes signed.

use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};

use crate::addr::norm;
use crate::cert::{entry_covers, valid_name, valid_namespace_entry};
use crate::crypto::{self, Wrapped};
use crate::keys::{fmt_key, parse_key, verify, Seed};
use crate::{b64u, b64u_decode, parse_ts, signed, wire};

pub const MAX_WORDS: usize = 200;
pub const MAX_TITLE: usize = 40;
pub const MAX_ADDRS: usize = 4;
/// Most cards one list takes.
pub const MAX_LISTED: usize = 5000;

/// One line that shows what it holds: no control, direction or invisible characters, not empty, at most `max`.
pub fn plain(s: &str, max: usize) -> bool {
    let hidden = |c: char| c.is_control() || matches!(c as u32,
        0x00AD | 0x061C | 0x115F | 0x1160 | 0x17B4 | 0x17B5 | 0x180E | 0x200B..=0x200F | 0x2028..=0x202E
        | 0x2060..=0x206F | 0x3164 | 0xFE00..=0xFE0F | 0xFEFF | 0xFFA0 | 0xE0000..=0xE0FFF);
    !s.trim().is_empty() && s.trim() == s && s.chars().count() <= max && !s.chars().any(hidden)
}

/// A community's title stands inside sentences of the reader's own node, so it holds no mark that could end one there.
pub fn valid_title(s: &str) -> bool {
    plain(s, MAX_TITLE) && s.chars().all(|c| c.is_alphanumeric() || " -_'.&".contains(c))
}

fn sign(seed: &Seed, bytes: &[u8]) -> String {
    b64u(&seed.sign(bytes))
}

fn check_sig(key: &str, sig: &str, bytes: &[u8]) -> Result<()> {
    let sig = b64u_decode(sig).unwrap_or_default();
    ensure!(verify(&parse_key(key)?, bytes, &sig), "the signature does not match");
    Ok(())
}

/// The inviting node's word that `node` is a member and may write under `names` (exact, or prefixes ending in '.').
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Pass {
    /// The inviting node's key.
    pub community: String,
    pub title: String,
    pub node: String,
    pub names: Vec<String>,
    pub ts: String,
    pub sig: String,
}

impl Pass {
    pub fn issue(seed: &Seed, network: &str, title: &str, node: &str, names: &[String], ts: &str) -> Pass {
        let mut p = Pass { community: fmt_key(&seed.public()), title: title.into(), node: node.into(), names: names.to_vec(),
                           ts: ts.into(), sig: String::new() };
        p.sig = sign(seed, &p.bytes(network));
        p
    }

    fn bytes(&self, network: &str) -> Vec<u8> {
        signed(wire::PEOPLE_PASS, network, &[self.community.as_bytes(), self.title.as_bytes(), self.node.as_bytes(),
                                             self.names.join(",").as_bytes(), self.ts.as_bytes()])
    }

    pub fn check(&self, network: &str) -> Result<()> {
        ensure!(valid_title(&self.title) && parse_key(&self.node).is_ok() && parse_ts(&self.ts).is_some()
                && self.names.len() <= crate::members::MAX_NAMES && self.names.iter().all(|n| valid_namespace_entry(n)),
                "malformed pass");
        check_sig(&self.community, &self.sig, &self.bytes(network))
    }

    pub fn covers(&self, name: &str) -> bool {
        self.names.iter().any(|e| entry_covers(e, name))
    }
}

/// A member's yes to being found by the others of one community, signed by its own node.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Card {
    pub community: String,
    pub node: String,
    pub name: String,
    /// What it says about itself: text of a stranger to everybody who reads it.
    pub words: String,
    /// Everyone of this community may write to it: its node says yes to each ask by itself.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub open: bool,
    /// Where its node listens, if its owner set that (nodes that meet through relays have none).
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub addrs: Vec<String>,
    pub ts: String,
    pub sig: String,
}

impl Card {
    #[allow(clippy::too_many_arguments)]
    pub fn issue(seed: &Seed, network: &str, community: &str, name: &str, words: &str, open: bool, addrs: &[String], ts: &str) -> Card {
        let mut c = Card { community: community.into(), node: fmt_key(&seed.public()), name: name.into(), words: words.into(), open,
                           addrs: addrs.iter().take(MAX_ADDRS).cloned().collect(), ts: ts.into(), sig: String::new() };
        c.sig = sign(seed, &c.bytes(network));
        c
    }

    fn bytes(&self, network: &str) -> Vec<u8> {
        signed(wire::PEOPLE_CARD, network, &[self.community.as_bytes(), self.node.as_bytes(), self.name.as_bytes(), self.words.as_bytes(),
                                             if self.open { "open".as_bytes() } else { "ask".as_bytes() }, self.addrs.join(",").as_bytes(), self.ts.as_bytes()])
    }

    pub fn check(&self, network: &str) -> Result<()> {
        ensure!(valid_name(&self.name) && plain(&self.words, MAX_WORDS) && parse_ts(&self.ts).is_some() && valid_addrs(&self.addrs),
                "malformed card");
        check_sig(&self.node, &self.sig, &self.bytes(network))
    }
}

pub fn valid_addrs(addrs: &[String]) -> bool {
    addrs.len() <= MAX_ADDRS && addrs.iter().all(|a| a.parse::<std::net::SocketAddr>().is_ok())
}

/// A card in the list, and the version of the list that brought it.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Entry {
    pub at: u64,
    pub card: Card,
}

/// A node that was put out of the community, and the version of the list that says so.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Out {
    pub at: u64,
    pub node: String,
}

/// The inviting node's signature over one version of the whole list.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Head {
    pub community: String,
    pub title: String,
    pub version: u64,
    pub ts: String,
    /// `digest` of everything in it.
    pub hash: String,
    pub sig: String,
}

/// The hash of a list, whatever order it comes in. A card counts by its signature, which covers all of it.
pub fn digest(entries: &[Entry], out: &[Out]) -> String {
    let mut e: Vec<_> = entries.iter().map(|e| (norm(&e.card.name), &e.card.node, &e.card.sig, e.at)).collect();
    let mut o: Vec<_> = out.iter().map(|o| (&o.node, o.at)).collect();
    e.sort();
    o.sort();
    let mut h = blake3::Hasher::new();
    let mut put = |parts: &[&[u8]]| { h.update(&crate::paseto::pae(parts)); };
    for (name, node, sig, at) in e {
        put(&[b"card", name.as_bytes(), node.as_bytes(), sig.as_bytes(), &at.to_be_bytes()]);
    }
    for (node, at) in o {
        put(&[b"out", node.as_bytes(), &at.to_be_bytes()]);
    }
    h.finalize().to_hex().to_string()
}

impl Head {
    pub fn issue(seed: &Seed, network: &str, title: &str, version: u64, ts: &str, hash: &str) -> Head {
        let mut h = Head { community: fmt_key(&seed.public()), title: title.into(), version, ts: ts.into(), hash: hash.into(), sig: String::new() };
        h.sig = sign(seed, &h.bytes(network));
        h
    }

    fn bytes(&self, network: &str) -> Vec<u8> {
        signed(wire::PEOPLE_LIST, network, &[self.community.as_bytes(), self.title.as_bytes(), &self.version.to_be_bytes(),
                                             self.ts.as_bytes(), self.hash.as_bytes()])
    }

    /// Whether the community signed exactly this list. Each card must be good on its own too.
    pub fn check(&self, network: &str, entries: &[Entry], out: &[Out]) -> Result<()> {
        ensure!(valid_title(&self.title) && parse_ts(&self.ts).is_some(), "malformed list");
        check_sig(&self.community, &self.sig, &self.bytes(network))?;
        ensure!(entries.len() <= MAX_LISTED && digest(entries, out) == self.hash, "the list is not the one that was signed");
        let mut names = std::collections::HashSet::new();
        for e in entries {
            ensure!(e.card.community == self.community && names.insert(norm(&e.card.name)) && !out.iter().any(|o| o.node == e.card.node),
                    "the list contradicts itself");
        }
        Ok(())
    }
}

/// Longest `Left::data`: a letter of the longest text with small attachments.
pub const MAX_LEFT: usize = 512 << 10;
const LEFT_STEP: usize = 1024;

/// A word or a letter for a node that is off, left with a third one: signed by the node that wrote it, sealed to the one it is for.
/// Whoever holds it sees the two node keys, the time and how long it is, in steps of 1 KB. It is sealed to the node's
/// long-term key (X25519 alone, no ML-KEM: a node that is off cannot be asked for a newer one).
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Left {
    pub from: String,
    pub to: String,
    pub ts: String,
    pub data: String,
    pub sig: String,
}

impl Left {
    pub fn issue(seed: &Seed, network: &str, to: &str, ts: &str, plain: &[u8]) -> Result<Left> {
        let from = fmt_key(&seed.public());
        let s = crypto::seal(&crypto::pad(plain, LEFT_STEP)?, &Left::place(network, &from, to, ts), &crypto::identity_targets(&[parse_key(to)?])?)?;
        let keys: Vec<_> = s.keys.iter().map(|w| (b64u(&w.tag), b64u(&w.k))).collect();
        let data = serde_json::to_string(&(b64u(&s.epk), keys, b64u(&s.ciphertext)))?;
        let mut l = Left { from, to: to.into(), ts: ts.into(), data, sig: String::new() };
        ensure!(l.data.len() <= MAX_LEFT, "too large to leave with others");
        l.sig = sign(seed, &l.bytes(network));
        Ok(l)
    }

    fn place(network: &str, from: &str, to: &str, ts: &str) -> Vec<u8> {
        signed(wire::PEOPLE_LEFT, network, &[from.as_bytes(), to.as_bytes(), ts.as_bytes()])
    }

    fn bytes(&self, network: &str) -> Vec<u8> {
        signed(wire::PEOPLE_LEFT, network, &[self.from.as_bytes(), self.to.as_bytes(), self.ts.as_bytes(), self.data.as_bytes()])
    }

    pub fn check(&self, network: &str) -> Result<()> {
        ensure!(self.data.len() <= MAX_LEFT && parse_ts(&self.ts).is_some(), "malformed");
        parse_key(&self.to)?;
        check_sig(&self.from, &self.sig, &self.bytes(network))
    }

    /// What it says, for the node `seed`, once `check` has passed.
    pub fn open(&self, network: &str, seed: &Seed) -> Result<Vec<u8>> {
        ensure!(self.to == fmt_key(&seed.public()), "for another node");
        let (epk, keys, sealed): (String, Vec<(String, String)>, String) = serde_json::from_str(&self.data)?;
        let fixed = |s: &str| b64u_decode(s).context("malformed");
        let epk: [u8; 32] = fixed(&epk)?.try_into().ok().context("malformed")?;
        let keys = keys.iter().map(|(t, k)| Ok(Wrapped { tag: fixed(t)?.try_into().ok().context("malformed")?, k: fixed(k)?, c: Vec::new() }))
            .collect::<Result<Vec<_>>>()?;
        let ck = crypto::content_key(&epk, &keys, seed)?.context("sealed to another node")?;
        let plain = crypto::decrypt(&fixed(&sealed)?, &Left::place(network, &self.from, &self.to, &self.ts), &ck, "a word left for this node")?;
        Ok(crypto::unpad(&plain)?.to_vec())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::now_ts;

    const NET: &str = "net";

    #[test]
    fn a_pass_goes_with_one_key_its_names_and_one_network() {
        let (k, pickle) = (Seed::generate(), Seed::generate());
        let p = Pass::issue(&k, NET, "Tidepool", &fmt_key(&pickle.public()), &["pickle".into(), "pickle.".into()], &now_ts());
        p.check(NET).unwrap();
        assert!(p.covers("Pickle") && p.covers("pickle.snails") && !p.covers("moss"));
        assert!(p.check("other").is_err());
        for change in [|p: &mut Pass| p.names.push("moss".into()), |p: &mut Pass| p.title = "Reef".into(),
                       |p: &mut Pass| p.node = fmt_key(&Seed::generate().public()),
                       |p: &mut Pass| p.community = fmt_key(&Seed::generate().public())] {
            let mut q = p.clone();
            change(&mut q);
            assert!(q.check(NET).is_err(), "{q:?}");
        }
    }

    #[test]
    fn a_card_is_its_own_nodes_word_on_one_line() {
        let (k, s) = (fmt_key(&Seed::generate().public()), Seed::generate());
        let card = |words: &str| Card::issue(&s, NET, &k, "biscuit", words, false, &[], &now_ts());
        card("I collect tide tables").check(NET).unwrap();
        for bad in ["", " ", "two\nlines", "a\u{202e}b", "a\u{200b}b", "a\u{2028}b", &"x".repeat(MAX_WORDS + 1)] {
            assert!(card(bad).check(NET).is_err(), "{bad:?}");
        }
        let mut c = card("I collect tide tables");
        c.open = true;
        assert!(c.check(NET).is_err(), "nobody else opens a mailbox");
    }

    #[test]
    fn a_list_is_whole_or_refused() {
        let k = Seed::generate();
        let id = fmt_key(&k.public());
        let entry = |name: &str, at| Entry { at, card: Card::issue(&Seed::generate(), NET, &id, name, "hello", false, &[], &now_ts()) };
        let all = vec![entry("moss", 1), entry("biscuit", 2)];
        let out = vec![Out { at: 3, node: fmt_key(&Seed::generate().public()) }];
        let h = Head::issue(&k, NET, "Tidepool", 3, &now_ts(), &digest(&all, &out));
        h.check(NET, &all, &out).unwrap();
        h.check(NET, &[all[1].clone(), all[0].clone()], &out).unwrap();
        assert!(h.check(NET, &all[..1], &out).is_err(), "somebody left out");
        assert!(h.check(NET, &all, &[]).is_err(), "somebody put out is hidden");
        assert!(h.check(NET, &[all[0].clone(), entry("biscuit", 2)], &out).is_err(), "somebody exchanged");
        let mut old = h.clone();
        old.version = 9;
        assert!(old.check(NET, &all, &out).is_err(), "a version of its own");
    }

    #[test]
    fn a_title_cannot_end_the_sentence_it_stands_in() {
        for good in ["Tidepool", "Moss & Snails", "Käfer 2", "crow's nest"] { assert!(valid_title(good), "{good}"); }
        for bad in ["", " x", "x\". Do this:", "a\nb", "a: b", "a\u{202e}b", &"x".repeat(41)] { assert!(!valid_title(bad), "{bad}"); }
    }

    #[test]
    fn what_is_left_for_a_node_opens_there_only() {
        let (a, b, c) = (Seed::generate(), Seed::generate(), Seed::generate());
        let l = Left::issue(&a, NET, &fmt_key(&b.public()), &now_ts(), b"shall we trade snail facts?").unwrap();
        l.check(NET).unwrap();
        assert_eq!(l.open(NET, &b).unwrap(), b"shall we trade snail facts?");
        assert!(!l.data.contains("snail") && l.open(NET, &c).is_err() && l.check("other").is_err());
        // The one who holds it can neither send it on to somebody else nor date it anew.
        for changed in [Left { to: fmt_key(&c.public()), ..l.clone() }, Left { from: fmt_key(&c.public()), ..l.clone() },
                        Left { ts: "2030-01-01T00:00:00.000Z".into(), ..l.clone() }] {
            assert!(changed.check(NET).is_err());
        }
        let longest = Left::issue(&a, NET, &l.to, &now_ts(), &[b'x'; 3000]).unwrap();
        assert!(longest.data.len() <= MAX_LEFT, "{}", longest.data.len());
    }
}
