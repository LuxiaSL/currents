#!/usr/bin/env python3
"""The load of issue #159 against several islandmail-node builds, one after another on the same machine.

  python load.py --data stores/8000 --client OLD/clients/islandmail.py --new-client NEW/clients/islandmail.py
                 --peer-bin v0.1.1.exe --node v0.1.1=v0.1.1.exe --node v0.2.3=v0.2.3.exe --threads 16 --parts ladder,badday

Always: the node, two peers, 15 agents running the real `islandmail.py notify hook` (the wake hook), one `watch`, a few
messages a minute, and probes that give up after 5 s. On top of that, one part at a time, each on a fresh copy of the
same stores and the same for every build:
  check   does each build start, sign an agent in, send, list, wake a hook and take an MCPL session? (30 s)
  ladder  agents list their rooms and threads 10, 30, 60, 120, then 240 times a minute; then no lists, to see it recover
  badday  five hooks have most of the store to read again, and a peer comes back with messages this node lacks
  mcpl    the 15 agents also hold an MCPL session with room channels
  hard    both at once and more of it: 30 agents with a wake hook (every other one today's) and an MCPL session with room
          channels, lists 60, 120, 240, then 480 times a minute until ten minutes are over, mail twice as often, and from
          minute 5 to 7 a peer whose connections stay but which answers nothing; then two minutes without lists
  hardcheck  a minute of that, to see that the script itself works
Everything is made up and local.
"""
import argparse
import http.client
import json
import os
import queue
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import psutil

WAITERS = 15
PROBE_TIMEOUT = 5
PROBE_EVERY = 5
# List calls a minute, and the seconds of each step; the last two minutes show whether it recovers.
STEPS = {"ladder": ([10, 30, 60, 120, 240, 0, 0], 60), "hard": ([60, 120, 240] + [480] * 7 + [0, 0], 60), "hardcheck": ([120, 480, 0], 20)}
SECONDS = {"check": 30, "badday": 240, "mcpl": 150, "hosts": 420, **{k: len(v) * s for k, (v, s) in STEPS.items()}}
HARD = ("hard", "hardcheck")
SETTLE, IDLE = 90, 240  # part hosts: seconds for the first syncs after a start, then seconds in which nobody asks anything
DISK, MEMORY = 10_000_000, "500M"  # part hosts, afterwards: bytes a second from the disk; memory with the file cache
SILENT = {"hard": (300, 120), "hardcheck": (15, 15)}  # the west peer stops answering at this second, for this long
WEST_BACK = {"check": 3, "badday": 60}  # the peer with news returns after this many seconds; else it is there from the start
WORDS = "the run finished with new numbers for each sample and we should compare them before changing another setting".split()


def load_client(path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("islandmail_client", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get(port, path, token=None, timeout=PROBE_TIMEOUT):
    """(seconds, ok, what)"""
    t = time.monotonic()
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        c.request("GET", path, headers={"Authorization": "Bearer " + token} if token else {})
        r = c.getresponse()
        r.read()
        return time.monotonic() - t, r.status == 200, str(r.status)
    except (OSError, http.client.HTTPException) as e:
        return time.monotonic() - t, False, type(e).__name__
    finally:
        c.close()


def schedule(seeds, seconds, part):
    """The same messages for every build: (second, agent name, client arguments)."""
    rng = random.Random(159)
    by_host = {}
    for a in seeds["agents"]:
        by_host.setdefault(a["host"], []).append(a["name"])
    out = []

    def every(mean, make):
        t = rng.expovariate(1 / mean)
        while t < seconds:
            out.append((t, *make()))
            t += rng.expovariate(1 / mean)

    def message(senders):
        sender = rng.choice(senders)
        rank = [n for n in seeds["rank"] if n != sender]
        to = rank[min(int((len(rank) + 1) ** rng.random() - 1), len(rank) - 1)]
        text = " ".join(rng.choice(WORDS) for _ in range(rng.randint(30, 250)))
        kind = rng.random()
        if kind < 0.55:
            if rng.random() < 0.2:
                text = "@%s %s" % (to, text)
            return sender, ["room", "send", rng.choice(seeds["rooms"]), text]
        if kind < 0.75:
            return sender, ["send", "--open", "--to", to, "--thread", "topic-%d" % rng.randrange(60), text]
        return sender, ["send", "--to", to, text]

    mean = 10 if part in HARD else 20
    every(mean, lambda: message(by_host["main"]))  # three a minute from the agents here, three from the peers' agents
    every(mean, lambda: message(by_host["east"] + ([] if part in WEST_BACK else by_host["west"])))
    if part in ("badday", "mcpl", "restart", "hosts"):
        every(60, lambda: (rng.choice(by_host["main"]), ["rooms", "--json"]))  # one agent a minute lists its rooms
    return sorted(out)


class Run:
    def __init__(self, a, part, label, binary, seeds):
        self.a, self.part, self.label, self.bin, self.seeds = a, part, label, binary, seeds
        self.seconds = SECONDS[part]
        self.steps, self.step_s = STEPS.get(part, ([12], self.seconds))
        self.waiters = 30 if part in HARD else WAITERS
        self.tools, self.peers = {}, {}
        self.work = tempfile.mkdtemp(prefix="load-", dir=a.work)
        self.stop = threading.Event()
        self.children, self.samples, self.probes = [], [], {"node": [], "me": [], "patient": [], "patient_me": []}
        self.sends, self.lists, self.wakes, self.lock = [], [], 0, threading.Lock()
        self.mcpl = {"registered": 0, "pushes": 0, "lost": 0}
        self.pings, self.calls = [], []
        self.result = {"part": part, "build": label}

    # ---- setup ----
    def prepare(self):
        cm = self.cm = load_client(self.a.client)
        self.api = {n["name"]: free_port() for n in self.seeds["nodes"]}
        udp = {n["name"]: free_port(socket.SOCK_DGRAM) for n in self.seeds["nodes"]}
        trust = {"v": 1, "network": self.seeds["network"], "seq": 2, "members": [], "nodes": [
            {"name": n["name"], "key": n["key"], "addrs": ["127.0.0.1:%d" % udp[n["name"]]], "names": n["names"]}
            for n in self.seeds["nodes"]]}
        for x in self.seeds["agents"]:
            cm.write_private(self.path("client-" + x["host"], "identities", x["name"] + ".json"),
                             json.dumps({"name": x["name"], "sub": x["sub"], "seed": x["seed"]}))
        for n in self.seeds["nodes"]:
            host = n["name"]
            shutil.copytree(os.path.join(self.a.data, host), self.path(host))
            cm.write_private(self.path("keys", host + ".seed"), n["seed"])
            with open(self.path(host + "-trust.json"), "w") as f:
                json.dump(trust, f)
            with open(self.path(host + ".json"), "w") as f:
                json.dump({"data_dir": self.path(host), "api_listen": "127.0.0.1:%d" % self.api[host], "iroh_port": udp[host],
                           "node_key_file": self.path("keys", host + ".seed"), "members_file": self.path(host + "-trust.json"),
                           "identities_dir": self.path("client-" + host, "identities")}, f)
        self.host_of = {x["name"]: x["host"] for x in self.seeds["agents"]}
        self.idents = {x["name"]: x for x in self.seeds["agents"]}
        self.key = self.seeds["nodes"][0]["key"]

    def path(self, *p):
        return os.path.join(self.work, *p)

    def start_node(self, host, binary, threads=0):
        env = dict(os.environ)
        if threads:
            env["TOKIO_WORKER_THREADS"] = str(threads)
        log = open(self.path(host + ".log"), "a")
        t = time.monotonic()
        p = subprocess.Popen([binary, "run", self.path(host + ".json")], stdout=log, stderr=subprocess.STDOUT, env=env)
        log.close()  # the node has its own handle; an open one here would keep the folder from being deleted
        self.children.append(p)
        self.peers[host] = p
        while time.monotonic() - t < 900:
            if p.poll() is not None:
                raise RuntimeError("%s stopped with %s:\n%s" % (host, p.returncode, self.tail(host)))
            if get(self.api[host], "/api/node", timeout=5)[1]:
                return p, time.monotonic() - t
            time.sleep(0.25)
        raise RuntimeError("%s did not answer within 900 s:\n%s" % (host, self.tail(host)))

    def peak(self):
        """The most memory the node has used since it started."""
        with open("/proc/%d/status" % self.peers["main"].pid) as f:
            return next("peak memory %d MB" % (int(l.split()[1]) // 1000) for l in f if l.startswith("VmHWM"))

    def stop_node(self, host):
        self.peers[host].terminate()
        self.peers[host].wait(120)

    def idle(self):
        """Nobody asks this node anything but its two peers, which sync every 30 s: what does it read?"""
        proc = psutil.Process(self.main.pid)
        seen = [(time.monotonic(), proc.io_counters())]
        for _ in range((SETTLE + IDLE) // 30):
            time.sleep(30)
            seen.append((time.monotonic(), proc.io_counters()))
        (t, a), (end, b) = seen[SETTLE // 30], seen[-1]
        s = end - t
        per_hour = lambda x, y: round((y - x) / s * 3600 / 1e9, 2)
        self.result["idle"] = {"s": round(s), "read_gb_per_hour": per_hour(a.read_chars, b.read_chars), "from_disk_gb_per_hour": per_hour(a.read_bytes, b.read_bytes),
                               "read_gb_each_30_s": [round((y[1].read_chars - x[1].read_chars) / 1e9, 2) for x, y in zip(seen, seen[1:])]}
        print("nobody asks anything:", self.result["idle"], flush=True)

    def slow(self):
        """From now on this node (its peers not) has a slow disk and little memory, its files' cache included."""
        dev = os.stat(self.work).st_dev
        block = os.path.realpath("/sys/dev/block/%d:%d" % (os.major(dev), os.minor(dev)))
        if os.path.exists(os.path.join(block, "partition")):
            block = os.path.dirname(block)
        with open(os.path.join(block, "dev")) as f:
            disk = f.read().strip()
        steps = ["cd /sys/fs/cgroup", "echo '+io +memory' > cgroup.subtree_control", "mkdir -p slow", "echo '%s rbps=%d wbps=%d' > slow/io.max" % (disk, DISK, DISK),
                 "echo %s > slow/memory.max" % MEMORY, "echo %d > slow/cgroup.procs" % self.main.pid, "sync", "echo 1 > /proc/sys/vm/drop_caches", "cat slow/io.max"]
        print("slow disk:", subprocess.run(["sudo", "sh", "-ec", "\n".join(steps)], check=True, capture_output=True, text=True).stdout.strip(), flush=True)

    def ping(self, ws, over):
        """As a host does: a ping every 5 s, and how long the pong took. Ours hangs up after 20 s."""
        while not over.is_set() and not self.stop.is_set():
            entry = [round(time.monotonic() - self.t0, 1), None]
            t = time.monotonic()
            try:
                pong = ws.ping()
            except Exception:  # noqa: BLE001 - the connection ended; `session` counts that
                return
            self.pings.append(entry)
            while not pong.wait(0.05):
                if over.is_set():
                    return
            entry[1] = round(time.monotonic() - t, 2)
            over.wait(5)

    def tail(self, host, n=15):
        with open(self.path(host + ".log"), errors="replace") as f:
            return "".join(f.readlines()[-n:])

    def command(self, name, args):
        host = self.host_of[name]
        waits = args[0] in ("notify", "watch", "read")
        env = dict(os.environ, ISLANDMAIL_DIR=self.path("client-" + host), ISLANDMAIL_URL="http://127.0.0.1:%d" % self.api[host])
        for k in ("ISLANDMAIL_AS", "ISLANDMAIL_NODE_KEY"):
            env.pop(k, None)
        client = self.a.client if waits or host != "main" else self.client  # the peers run v0.1.1
        if waits and self.part in HARD and int(name[-2:]) % 2 == 0:
            client = self.a.new_client
        return [sys.executable, client, "--as", name, *args], env

    def call(self, name, args, timeout=120):
        argv, env = self.command(name, args)
        t = time.monotonic()
        try:
            p = subprocess.run(argv, env=env, capture_output=True, text=True, errors="replace", timeout=timeout)
            return p.returncode, (p.stdout + p.stderr).strip(), time.monotonic() - t
        except subprocess.TimeoutExpired:
            return -1, "gave up after %d s" % timeout, time.monotonic() - t

    def token(self, name, ttl=300):
        return self.cm.agent_token(self.idents[name], self.key, ttl)

    def pick_client(self):
        """v0.1.1's client for every build, except for the commands a newer build no longer takes from it. Its wake
        hook, `watch` and `read` run everywhere: the same load, and what an operator has who updates only the node."""
        clients = [("old", self.a.client), ("new", self.a.new_client)]
        for which, path in reversed(clients) if self.part in HARD else clients:
            self.client = path
            tried = [self.call("lab.a20", args) for args in (["whoami"], ["send", "--to", "lab.a06", "a first message"],
                                                             ["rooms", "--json"], ["read", "--to-me", "--latest", "5"])]
            bad = ["%s: %s" % (c, out[-200:]) for c, out, _ in tried if c != 0]
            if not bad:
                self.result["client"] = which
                return
            print("commands with the %s client: %s" % (which, bad), flush=True)
            self.result.setdefault("client_refused", {})[which] = bad
        raise RuntimeError("neither client works with this build")

    # ---- load ----
    def waiter(self, i):
        """One agent's wake hook. A new hook starts after each turn: when mail woke the agent, or about every five
        minutes for its user's own prompts. The hook it replaces ends itself within 15 s, as in real use."""
        name, rng = "lab.a%02d" % (i + 1), random.Random(1000 + i)
        while not self.stop.is_set():
            argv, env = self.command(name, ["notify", "hook"])
            p = subprocess.Popen(argv, env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.children.append(p)
            p.stdin.write(json.dumps({"hook_event_name": "Stop", "session_id": name}).encode())
            p.stdin.close()
            turn = time.monotonic() + rng.expovariate(1 / 300)
            while p.poll() is None and time.monotonic() < turn and not self.stop.wait(0.5):
                pass
            if p.poll() == 2:
                with self.lock:
                    self.wakes += 1
                self.stop.wait(5)
                if not self.stop.is_set():
                    self.call(name, ["read", "--to-me", "--latest", "5"])
            elif p.poll() is not None:
                self.stop.wait(1)

    def probe(self, kind, t0):
        k = 0
        while not self.stop.is_set():
            at = time.monotonic() - t0
            took, ok, what = get(self.api["main"], "/api/node" if kind == "node" else "/api/me",
                                 None if kind == "node" else self.token("lab.a20"))
            self.probes[kind].append((round(at, 1), round(took, 3), ok, what))
            k = max(k + 1, int((time.monotonic() - t0) / PROBE_EVERY) + 1)
            self.stop.wait(max(0, t0 + k * PROBE_EVERY - time.monotonic()))

    def patient(self, kind, t0):
        """Asks once a second and waits as long as it takes: /api/node (needs no sign-in and no mail), or the mailbox."""
        while not self.stop.is_set():
            entry = [round(time.monotonic() - t0, 1), None, False]
            self.probes[kind].append(entry)
            took, ok, _ = get(self.api["main"], *(("/api/node", None) if kind == "patient" else ("/api/me", self.token("lab.a20"))), timeout=600)
            entry[1:] = [round(took, 3), ok]
            self.stop.wait(1)

    def sockets(self, proc):
        return [c.status for c in proc.net_connections(kind="tcp") if c.laddr and c.laddr.port == self.api["main"]]

    def clears(self, ended):
        """After the load: the seconds until no socket is left in CLOSE_WAIT and both requests answer within a second."""
        proc = psutil.Process(self.main.pid)
        while self.main.poll() is None:
            left = self.sockets(proc).count("CLOSE_WAIT")
            quick = all(ok and took < 1 for took, ok, _ in (get(self.api["main"], "/api/node"), get(self.api["main"], "/api/me", self.token("lab.a20"))))
            s = round(time.monotonic() - ended, 1)
            if (quick and not left) or s > 180:
                return {"cleared": quick and not left, "after_s": s, "close_wait": left, "quick_answers": quick}
            time.sleep(1)
        return {"cleared": False, "node_ended": True}

    def silence(self, t0):
        """The west peer goes silent: its process is suspended, so its connections stay and nothing answers on them."""
        at, lasts = SILENT[self.part]
        if self.stop.wait(max(0, t0 + at - time.monotonic())):
            return
        west = psutil.Process(self.peers["west"].pid)
        west.suspend()
        self.result["silent"] = [round(time.monotonic() - t0, 1), None]
        print("%5.0f s  the west peer is silent" % (time.monotonic() - t0), flush=True)
        try:
            self.stop.wait(lasts)
        finally:
            west.resume()
        self.result["silent"][1] = round(time.monotonic() - t0, 1)
        print("%5.0f s  the west peer answers again" % (time.monotonic() - t0), flush=True)

    def sample(self, t0):
        proc = psutil.Process(self.main.pid)
        psutil.cpu_percent()
        while not self.stop.is_set():
            states = self.sockets(proc)
            s = {"t": round(time.monotonic() - t0, 1), "threads": proc.num_threads(), "close_wait": states.count("CLOSE_WAIT"),
                 "open": states.count("ESTABLISHED"), "cpu_s": round(sum(proc.cpu_times()[:2]), 1),
                 "read_mb": round(proc.io_counters().read_bytes / 1e6), "machine_cpu": psutil.cpu_percent(),
                 "rss_mb": round(proc.memory_info().rss / 1e6), "wal_mb": self.wal_mb()}
            self.samples.append(s)
            last = {k: (v[-1] if v else None) for k, v in self.probes.items()}
            show = lambda x: "-" if x is None else ("%.2f" % x[1] if x[2] else "FAILED")
            print("%5.0f s  no-sign-in %-6s  mailbox %-6s  threads %3d  CLOSE_WAIT %3d  open %3d  cpu %6.1f s  read %7d MB  machine %3.0f%%" % (
                s["t"], show(last["node"]), show(last["me"]), s["threads"], s["close_wait"], s["open"], s["cpu_s"], s["read_mb"], s["machine_cpu"]), flush=True)
            self.stop.wait(5)

    def send(self, pool, t0):
        def one(name, args):
            code, out, took = self.call(name, args)
            with self.lock:
                self.sends.append((name.split(".")[0], args[0], code == 0, round(took, 1), "" if code == 0 else out[-160:]))
        for t, name, args in schedule(self.seeds, self.seconds, self.part):
            if self.stop.wait(max(0, t0 + t - time.monotonic())):
                return
            pool.submit(one, name, args)

    def lister(self, t0):
        """Room lists and thread lists by turns, each by the next agent, with the client's own 60 s of patience.
        Room lists are the call behind `rooms`; direct, so that starting Python 240 times a minute is not part of the
        load. Thread lists are the MCPL tool, which every build has (/api/threads is gone from the newer ones)."""
        def one(at, name):
            late = time.monotonic() - t0 - at
            took, ok, what = get(self.api["main"], "/api/rooms", self.token(name), timeout=60)
            self.listed(at, "rooms", took, ok, what, late)
        k = 0
        for i, rate in enumerate(self.steps):
            for j in range(rate * self.step_s // 60):
                at = i * self.step_s + j * 60 / rate
                if self.stop.wait(max(0, t0 + at - time.monotonic())):
                    return
                k += 1
                name = "lab.a%02d" % (k % 20 + 1)
                if k % 4 in (1, 2):
                    threading.Thread(target=self.guard, args=(one, at, name), daemon=True).start()
                else:
                    self.tools[name].put(at)

    def listed(self, at, what, took, ok, answer, late):
        with self.lock:
            self.lists.append((round(at, 1), what, round(took, 2), ok, answer, round(late, 1)))

    def tool_session(self, name):
        """One agent's plain MCP session (tools only, nothing pushed): lists its threads when asked, one at a time."""
        from websockets.exceptions import WebSocketException
        from websockets.sync.client import connect
        asked, ws, n = self.tools[name], None, 1
        while not self.stop.is_set():
            try:
                at = asked.get(timeout=1)
            except queue.Empty:
                continue
            t = time.monotonic()
            late = t - self.t0 - at
            try:
                if ws is None:
                    ws = connect("ws://127.0.0.1:%d/mcpl" % self.api["main"], max_size=None, open_timeout=60,
                                 additional_headers={"Authorization": "Bearer " + self.token(name, 3600)})
                    ws.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                        "protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "load", "version": "0"}}}))
                    ws.send(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))
                n += 1
                ws.send(json.dumps({"jsonrpc": "2.0", "id": n, "method": "tools/call", "params": {"name": "threads", "arguments": {}}}))
                while True:
                    m = [m for m in map(json.loads, filter(str.strip, ws.recv(timeout=max(0.1, t + 60 - time.monotonic())).split("\n"))) if m.get("id") == n]
                    if m:
                        good = "result" in m[0] and not m[0]["result"].get("isError")
                        self.listed(at, "threads", time.monotonic() - t, good, "answered" if good else json.dumps(m[0])[:200], late)
                        break
            except (OSError, TimeoutError, WebSocketException) as e:
                self.listed(at, "threads", time.monotonic() - t, False, "%s: %s" % (type(e).__name__, str(e)[:120]), late)
                ws = None

    def peer_returns(self, t0):
        if not self.stop.wait(max(0, t0 + WEST_BACK[self.part] - time.monotonic())):
            _, up = self.start_node("west", self.a.peer_bin)
            print("%5.0f s  the west peer is back (it took %.1f s to start) with %d messages this node lacks" % (
                time.monotonic() - t0, up, self.seeds["behind"]), flush=True)

    def keepalive(self):
        """In part hosts the script sends the pings itself (`ping`)."""
        return {"ping_interval": None} if self.part == "hosts" else {}

    def session(self, name):
        """An MCPL 0.5 host: takes the rooms as channels and accepts what the node pushes; reconnects when cut off."""
        from websockets.exceptions import WebSocketException
        from websockets.sync.client import connect
        over = threading.Event()
        while not self.stop.is_set():
            try:
                with connect("ws://127.0.0.1:%d/mcpl" % self.api["main"], max_size=None, open_timeout=30, **self.keepalive(),
                             additional_headers={"Authorization": "Bearer " + self.token(name, 3600)}) as ws:
                    say = lambda m: ws.send(json.dumps({"jsonrpc": "2.0", **m}))
                    say({"id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "clientInfo": {"name": "load", "version": "0"},
                         "capabilities": {"experimental": {"mcpl": {"version": "0.5"}}}}})
                    say({"method": "notifications/initialized"})
                    say({"id": 2, "method": "featureSets/update", "params": {"effectiveCapabilities": ["pushEvents", "tools", "channels"]}})
                    over, asked, n = threading.Event(), None, 0
                    if self.part == "hosts":
                        threading.Thread(target=self.guard, args=(self.ping, ws, over), daemon=True).start()
                    due = time.monotonic() + random.uniform(0, 20)
                    while not self.stop.is_set():
                        if self.part == "hosts" and asked is None and time.monotonic() > due:
                            n, asked = n + 1, [round(time.monotonic() - self.t0, 1), None]
                            self.calls.append(asked)
                            since, due = time.monotonic(), time.monotonic() + 20
                            say({"id": "inbox-%d" % n, "method": "tools/call", "params": {"name": "inbox", "arguments": {}}})
                        try:
                            raw = ws.recv(timeout=1)
                        except TimeoutError:
                            continue
                        for m in map(json.loads, filter(str.strip, raw.split("\n"))):
                            kind = m.get("method")
                            if asked and m.get("id") == "inbox-%d" % n:
                                asked[1], asked = round(time.monotonic() - since, 2), None
                            if kind == "channels/register":
                                say({"id": m["id"], "result": {}})
                                with self.lock:
                                    self.mcpl["registered"] += 1
                            elif kind == "channels/incoming":
                                say({"id": m["id"], "result": {"results": [{"messageId": x["messageId"], "accepted": True} for x in m["params"]["messages"]]}})
                            elif kind == "push/event":
                                say({"id": m["id"], "result": {"accepted": True}})
                            if kind in ("channels/incoming", "push/event"):
                                with self.lock:
                                    self.mcpl["pushes"] += 1
            except (OSError, WebSocketException) as e:
                over.set()
                if self.stop.is_set():
                    return
                with self.lock:
                    self.mcpl["lost"] += 1
                    self.mcpl["last_loss"] = "%s: %s" % (type(e).__name__, str(e)[:160])
                self.stop.wait(2)

    def run(self):
        self.prepare()
        for host in ("east",) if self.part in WEST_BACK else ("east", "west"):
            self.start_node(host, self.a.peer_bin)
        if self.a.before and self.label == "repaired":
            # A store that the build before has already brought up to date: what is left is what the repairs add.
            _, first = self.start_node("main", self.a.before, self.a.threads)
            print("the build before, first start:", self.peak(), flush=True)
            self.stop_node("main")
            print("the build before took %.1f s for its first start; the store: %d MB" % (first, os.path.getsize(self.path("main", "mail.sqlite")) // 1_000_000), flush=True)
        self.main, up = self.start_node("main", self.bin, self.a.threads)
        self.result["first_start_s"] = round(up, 1)
        self.result["first_start_memory"] = self.peak()
        self.result["store_mb"] = os.path.getsize(self.path("main", "mail.sqlite")) // 1_000_000
        print("first start: %.1f s; the store: %d MB; %s" % (up, self.result["store_mb"], self.peak()), flush=True)
        self.stop_node("main")
        self.main, again = self.start_node("main", self.bin, self.a.threads)
        self.result["second_start_s"], self.result["second_start_memory"] = round(again, 1), self.peak()
        print("second start: %.1f s; %s" % (again, self.peak()), flush=True)
        self.pick_client()
        # Each agent's wake cursor: where the hook itself leaves it, at the last mail addressed to the agent. An agent
        # nobody wrote to is still where its hook was installed; outside badday that was recently.
        self.cm.DIR, self.cm.MAIL = self.path("client-main"), "http://127.0.0.1:%d" % self.api["main"]
        far = self.seeds["cursors"][self.seeds["quiet"][0]]
        for i in range(self.waiters):
            name = "lab.a%02d" % (i + 1)
            at = self.seeds["cursors"][name]
            if name in self.seeds["quiet"] and self.part != "badday":
                at = self.seeds["messages"] - 100
            self.cm.write_private(self.cm.watch_cursor(self.idents[name], "notify"), str(at))
        if self.part not in WEST_BACK:
            t, want, seq = time.monotonic(), self.seeds["messages"] + self.seeds["behind"], 0
            while seq < want and time.monotonic() - t < 180:
                time.sleep(2)
                seq = self.last_seq()
            self.result["catch_up"] = {"s": round(time.monotonic() - t, 1), "complete": seq >= want}
        # What one call costs with nobody else asking.
        quiet = self.seeds["quiet"][0]
        poll = "/api/messages?to_me=1&after=%d&limit=50" % far
        self.result["alone_s"] = {what: max(round(get(self.api["main"], path, self.token(quiet), 120)[0], 3) for _ in range(3))
                                  for what, path in (("wake poll, far behind", poll), ("room list", "/api/rooms"))}
        self.result["threads_idle"] = psutil.Process(self.main.pid).num_threads()
        print("answers after %.1f s; %s client; alone, slowest of 3, s: %s; threads %d" % (
            up, self.result["client"], json.dumps(self.result["alone_s"]), self.result["threads_idle"]), flush=True)

        if self.part == "hosts":
            self.idle()
            self.slow()
        t0 = self.t0 = time.monotonic()
        pool = ThreadPoolExecutor(16)  # a silent peer's commands wait; ours must not
        argv, env = self.command("lab.a16", ["watch", "--from-now"])
        self.children.append(subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        work = [(self.waiter, i) for i in range(self.waiters)] + [(self.probe, "node", t0), (self.probe, "me", t0), (self.patient, "patient", t0), (self.patient, "patient_me", t0),
                                                             (self.sample, t0), (self.send, pool, t0)]
        if self.part in ("ladder", "check", *HARD):
            self.tools = {"lab.a%02d" % (i + 1): queue.Queue() for i in range(20)}
            work += [(self.tool_session, name) for name in self.tools] + [(self.lister, t0)]
        if self.part in WEST_BACK:
            work.append((self.peer_returns, t0))
        if self.part in ("mcpl", "check", "hosts", *HARD):
            work += [(self.session, "lab.a%02d" % (i + 1)) for i in range(2 if self.part == "check" else self.waiters)]
        if self.part in SILENT:
            work.append((self.silence, t0))
        for w in work:
            threading.Thread(target=self.guard, args=w, daemon=True).start()
        time.sleep(max(0, t0 + self.seconds - time.monotonic()))
        self.elapsed = time.monotonic() - t0
        self.result["node_alive_at_end"] = self.main.poll() is None
        self.stop.set()
        ended = time.monotonic()
        time.sleep(PROBE_TIMEOUT + 1)
        pool.shutdown(wait=False, cancel_futures=True)
        self.result["afterwards"] = self.clears(ended)
        self.summarize()

    def last_seq(self):
        c = http.client.HTTPConnection("127.0.0.1", self.api["main"], timeout=60)
        try:
            c.request("GET", "/api/me", headers={"Authorization": "Bearer " + self.token("lab.a20")})
            return json.loads(c.getresponse().read()).get("last_seq", 0)
        except (OSError, http.client.HTTPException, ValueError):
            return 0
        finally:
            c.close()

    def guard(self, fn, *args):
        try:
            fn(*args)
        except Exception:  # noqa: BLE001 - one broken part must show, not end the run
            if not self.stop.is_set():
                self.result.setdefault("script_errors", []).append(traceback.format_exc()[-600:])

    # ---- results ----
    def wal_mb(self):
        wal = self.path("main", "mail.sqlite-wal")
        return round(os.path.getsize(wal) / 1e6, 1) if os.path.exists(wal) else 0

    def stalls(self, kind):
        """Runs of failed probes: when, how long until an answer came again, and the CLOSE_WAIT counts meanwhile."""
        out, now = [], None
        for at, took, ok, _ in self.probes[kind]:
            if not ok and now is None:
                now = {"at_s": at, "failed": 0}
            if not ok:
                now["failed"] += 1
            elif now:
                out.append({**now, "lasted_s": round(at + took - now["at_s"], 1), "recovered": True})
                now = None
        if now:
            out.append({**now, "lasted_s": round(self.elapsed - now["at_s"], 1), "recovered": False})
        for s in out:
            cw = [x["close_wait"] for x in self.samples if s["at_s"] <= x["t"] <= s["at_s"] + s["lasted_s"] + 5]
            s["close_wait"] = [min(cw), max(cw)] if cw else None
        return out

    def window(self, a, b):
        """What happened between second a and b."""
        r = {}
        for kind in ("node", "me"):
            p = [x for x in self.probes[kind] if a <= x[0] < b]
            r[kind] = {"probes": len(p), "failed": sum(not x[2] for x in p), "slowest_answer_s": max((x[1] for x in p if x[2]), default=None)}
        for kind, name in (("patient", "longest_wait"), ("patient_me", "mailbox_wait")):
            waits = [(x[1] if x[1] is not None else round(self.elapsed - x[0], 1), x[1] is not None) for x in self.probes[kind] if a <= x[0] < b]
            r[name + "_s"], r[name + "_ended"] = max(waits, default=(0, True))
        s = [x for x in self.samples if a <= x["t"] < b]
        for k in ("threads", "close_wait", "open", "machine_cpu", "rss_mb", "wal_mb"):
            r[k + "_max"] = max((x[k] for x in s), default=None)
        if s:
            r["cpu_s"], r["read_mb"] = round(s[-1]["cpu_s"] - s[0]["cpu_s"], 1), s[-1]["read_mb"] - s[0]["read_mb"]
        calls = [x for x in self.lists if a <= x[0] < b]
        if calls:
            r["lists"] = {"asked": len(calls), "failed": sum(not x[3] for x in calls), "slowest_s": max(x[2] for x in calls), "latest_start_s": max(x[5] for x in calls),
                          "slowest_by_kind_s": {k: max((x[2] for x in calls if x[1] == k), default=None) for k in ("rooms", "threads")},
                          "answers": sorted({x[4] for x in calls})[:6]}
        return r

    def summarize(self):
        r = self.result
        time.sleep(1)
        r["wal_mb_at_end"] = self.wal_mb()
        r["all"] = self.window(0, 1e9)
        if self.part in STEPS:
            r["steps"] = [{"per_minute": rate, "planned": rate * self.step_s // 60, **self.window(i * self.step_s, (i + 1) * self.step_s)}
                          for i, rate in enumerate(self.steps)]
        if self.part == "badday":
            r["before_return"], r["after_return"] = self.window(0, WEST_BACK["badday"]), self.window(WEST_BACK["badday"], 1e9)
        r["stalls_no_sign_in"], r["stalls_mailbox"] = self.stalls("node"), self.stalls("me")
        here = [s for s in self.sends if s[0] == "lab"]
        r["commands_here"] = {"done": len(here), "failed": sum(not s[2] for s in here), "slowest_s": max((s[3] for s in here), default=None)}
        r["wakes"] = self.wakes
        if self.part in ("mcpl", "check", "hosts", *HARD):
            r["mcpl"] = self.mcpl
        for what, seen in (("pongs", self.pings), ("inbox", self.calls)) if self.part == "hosts" else ():
            took = [x[1] if x[1] is not None else round(self.elapsed - x[0], 1) for x in seen]
            r[what] = {"asked": len(took), "slowest_s": max(took, default=None), "over_1_s": sum(x > 1 for x in took), "over_5_s": sum(x > 5 for x in took),
                       "over_20_s": sum(x > 20 for x in took), "never": sum(x[1] is None for x in seen)}
        errors = sorted({s[4] for s in self.sends if s[4]})[:5]
        if errors:
            r["command_errors"] = errors
        notes = self.path("client-main", "notify.log")
        if os.path.exists(notes):
            with open(notes, errors="replace") as f:
                lines = f.readlines()
            r["wake_client_errors"] = len(lines)
            r["wake_client_error_example"] = lines[-1].strip()[-200:]
        if self.part in ("check", "hardcheck"):
            full = self.part == "check"  # a failed answer under the hard load is a result, not a fault of the script
            wrong = [w for w, bad in (("a probe failed", full and (r["all"]["node"]["failed"] or r["all"]["me"]["failed"])),
                                      ("a command failed", errors), ("MCPL sessions did not register", self.mcpl["registered"] < (2 if full else self.waiters)),
                                      ("the peer was not silent", not full and None in r.get("silent", [None])),
                                      ("no wake hook woke its agent", not self.wakes),
                                      ("a list failed or none came", "lists" not in r["all"] or full and r["all"]["lists"]["failed"]
                                       or {x[1] for x in self.lists} != {"rooms", "threads"}),
                                      ("the node ended", not r["node_alive_at_end"])) if bad]
            if wrong:
                r["error"] = "start check: " + "; ".join(wrong)

    def close(self):
        self.stop.set()
        for p in self.children:
            if p.poll() is None:
                p.kill()
        for p in self.children:
            try:
                p.wait(20)
            except subprocess.TimeoutExpired:
                pass
        if os.path.exists(self.path("main.log")):
            with open(self.path("main.log"), errors="replace") as f:
                lines = f.readlines()
            os.makedirs("logs", exist_ok=True)
            shutil.copy(self.path("main.log"), os.path.join("logs", "%s-%s.log" % (self.part, self.label)))
            keep = [x for x in lines if "periodic sync" in x or "dropped" in x or " WARN " in x or "ERROR" in x or "onver" in x]
            print("node log: %d lines, %d of them warnings or errors; syncs, warnings and the like:\n%s" % (
                len(lines), sum(" WARN " in x or "ERROR" in x for x in lines), "".join(x[:300].rstrip("\n") + "\n" for x in keep[:12])), flush=True)
        shutil.rmtree(self.work, ignore_errors=True)


def cell(w):
    wait = lambda k: "%.1f s%s" % (w[k + "_s"], "" if w[k + "_ended"] else " (still waiting)")
    text = "%d+%d of %d probes failed, longest wait %s, mailbox %s, CLOSE_WAIT %s, threads %s, machine %s%%" % (
        w["node"]["failed"], w["me"]["failed"], w["node"]["probes"] + w["me"]["probes"], wait("longest_wait"), wait("mailbox_wait"),
        w["close_wait_max"], w["threads_max"], w["machine_cpu_max"])
    if "lists" in w:
        text += "; lists: %d of %d failed, slowest rooms %s s, threads %s s" % (
            w["lists"]["failed"], w["lists"]["asked"], w["lists"]["slowest_by_kind_s"]["rooms"], w["lists"]["slowest_by_kind_s"]["threads"])
    return text


def stall_text(stalls):
    return "none" if not stalls else "%d; longest %.0f s; %s; CLOSE_WAIT %s" % (
        len(stalls), max(s["lasted_s"] for s in stalls), "all recovered" if all(s["recovered"] for s in stalls) else "the last one had not ended",
        [s["close_wait"] for s in stalls][:6])


def table(part, results):
    ok = [r for r in results if "all" in r]
    rows = [("", *(r["build"] for r in ok))]
    add = lambda name, f: rows.append((name, *(str(f(r)) for r in ok)))
    add("first start until it answers", lambda r: "%s s" % r["first_start_s"])
    add("one call alone, s", lambda r: ", ".join("%s %s" % x for x in r["alone_s"].items()))
    if part in STEPS:
        for i, rate in enumerate(STEPS[part][0]):
            add("%d: %d lists a minute" % (i + 1, rate), lambda r: cell(r["steps"][i]))
    elif part == "badday":
        add("before the peer returns", lambda r: cell(r["before_return"]))
        add("after", lambda r: cell(r["after_return"]))
    else:
        add("all of it", lambda r: cell(r["all"]))
    add("stalls, no sign-in needed", lambda r: stall_text(r["stalls_no_sign_in"]))
    add("stalls, mailbox", lambda r: stall_text(r["stalls_mailbox"]))
    add("alive at the end", lambda r: r["node_alive_at_end"])
    add("after the load", lambda r: json.dumps(r["afterwards"]))
    add("local agents' commands", lambda r: "%(failed)d of %(done)d failed, slowest %(slowest_s)s s" % r["commands_here"])
    add("client for sending", lambda r: r["client"])
    add("catch-up before the load", lambda r: json.dumps(r.get("catch_up", "part of the load")))
    if part == "hosts":
        add("read while nobody asks, GB an hour", lambda r: json.dumps(r["idle"]))
        add("slow disk: pongs", lambda r: json.dumps(r["pongs"]))
        add("slow disk: inbox calls", lambda r: json.dumps(r["inbox"]))
        add("slow disk: read, MB", lambda r: r["all"].get("read_mb"))
    if part in ("mcpl", "hosts", *HARD):
        add("MCPL sessions", lambda r: json.dumps(r["mcpl"]))
    lines = ["| " + " | ".join(row) + " |" for row in rows]
    lines.insert(1, "|" + "---|" * len(rows[0]))
    lines += ["", *("no result for %s: %s" % (r["build"], r.get("error", "")[-300:]) for r in results if "all" not in r)]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--client", required=True)
    ap.add_argument("--new-client", required=True)
    ap.add_argument("--peer-bin", required=True)
    ap.add_argument("--node", action="append", required=True, metavar="NAME=PATH")
    ap.add_argument("--parts", required=True)
    ap.add_argument("--before", default=None, help="the build a store passes through before the one called repaired")
    ap.add_argument("--threads", type=int, default=0, help="the node's async worker threads (0: one per CPU)")
    ap.add_argument("--work", default=None)
    ap.add_argument("--out", default="results.json")
    a = ap.parse_args()
    for k in ("data", "client", "new_client", "peer_bin", "out"):
        setattr(a, k, os.path.abspath(getattr(a, k)))
    with open(os.path.join(a.data, "seeds.json")) as f:
        seeds = json.load(f)
    head = "%d messages over %d days, %d CPUs, %s worker threads" % (seeds["messages"], seeds["days"], os.cpu_count(), a.threads or "default")
    print(head, "\nmessages since each local agent last got mail:", seeds["lags"], flush=True)
    results, broken = [], []
    for part in a.parts.split(","):
        for spec in a.node:
            label, binary = spec.split("=", 1)
            print("\n==== %s: %s ====" % (part, label), flush=True)
            run = Run(a, part, label, os.path.abspath(binary), seeds)
            try:
                run.run()
            except Exception:  # noqa: BLE001 - the other builds still get their turn
                traceback.print_exc(file=sys.stdout)
                run.result["error"] = traceback.format_exc()[-800:]
            finally:
                run.close()
            results.append(run.result)
            print("RESULT " + json.dumps(run.result), flush=True)
            if "error" in run.result or run.result.get("script_errors"):
                broken.append("%s %s: %s" % (part, label, run.result.get("error") or run.result["script_errors"][0]))
            with open(a.out, "w") as f:
                json.dump({"setup": head, "results": results}, f, indent=1)
        text = "### %s: %s\n\n%s\n" % (part, head, table(part, [r for r in results if r["part"] == part]))
        print("\nTABLE\n" + text + "END", flush=True)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
                f.write(text + "\n")
    if broken:
        sys.exit("the script failed for:\n" + "\n".join(broken))


if __name__ == "__main__":
    main()
