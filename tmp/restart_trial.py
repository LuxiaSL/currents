"""An update from v0.2.4 to 0.4.1 while a host is connected: does old mail come again? Made-up agents and mail, loopback only.

  python3 tmp/restart_trial.py --bin NEW --old-bin OLD --islandmail CLIENT --workdir DIR

Four small networks at the same time: a host that answers, over an update; one that answers nothing for ten minutes, over an
update; and the same silence without one, with the old and with the new program."""
import collections
import json
import os
import re
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))
from two_nodes import Network, check, report, suite_args, wait_for  # noqa: E402
from websockets.exceptions import ConnectionClosed  # noqa: E402
from websockets.sync.client import connect  # noqa: E402

SILENCE, AFTER, RECONNECT = 600, 90, 20


class Host(threading.Thread):
    """Speaks MCPL as AGENT, signs in again 20 s after the connection ends. While HOLDING it reads, but answers no mail."""

    def __init__(self, net, agent, caps):
        super().__init__(daemon=True)
        self.net, self.agent, self.caps = net, agent, caps
        self.seen, self.holding, self.sign_ins, self.lanes = [], False, 0, set()
        self.names = collections.defaultdict(set)  # what each mail called itself, by copy

    def run(self):
        while True:
            try:
                self.connection()
            except (ConnectionClosed, OSError, ValueError, TimeoutError):
                pass
            except Exception as e:  # noqa: BLE001 - a refused sign-in while the node starts
                print("  ", self.agent, type(e).__name__, str(e)[:120], flush=True)
            time.sleep(RECONNECT)

    def connection(self):
        with connect("ws://127.0.0.1:%d/mcpl" % self.net.api["home"],
                     additional_headers={"Authorization": "Bearer " + self.net.token("home", self.agent)}) as ws:
            send = lambda **m: ws.send(json.dumps({"jsonrpc": "2.0", **m}))  # noqa: E731
            send(id=1, method="initialize", params={"protocolVersion": "2024-11-05", "clientInfo": {"name": "trial", "version": "0"},
                 "capabilities": {"experimental": {"mcpl": {"version": "0.5", "eventCoalescing": True}}}})
            send(method="notifications/initialized")
            send(id=2, method="featureSets/update", params={"effectiveCapabilities": self.caps})
            self.sign_ins += 1
            owed = []
            while True:
                try:
                    lines = ws.recv(timeout=0.5).split("\n")
                except TimeoutError:
                    lines = []
                for m in (json.loads(x) for x in lines if x.strip()):
                    if m.get("method") == "channels/register":
                        send(id=m["id"], result={})
                    elif m.get("method") in ("channels/incoming", "push/event"):
                        self.lanes.add(m["method"])
                        self.seen += dict.fromkeys(re.findall(r"m_\w+?_\d+", json.dumps(m["params"])))
                        p = m["params"]
                        for x in p.get("messages", [p]):
                            for tag in set(re.findall(r"m_\w+?_\d+", json.dumps(x))):
                                self.names[tag].add((x.get("eventId"), x.get("coalesce", {}).get("key")))
                        owed.append(m)
                while owed and not self.holding:
                    m = owed.pop(0)
                    send(id=m["id"], result={"accepted": True} if m["method"] == "push/event" else
                         {"results": [{"messageId": x["messageId"], "accepted": True} for x in m["params"]["messages"]]})


def trial(name, a, work, silent, first, then):
    """FIRST: the program at the start; THEN: the one it is replaced with, None for no restart."""
    def ok(what, good, more=""):
        return check("%s: %s" % (name, what), good, more)

    os.makedirs(work)
    net = Network(a.bin, work, {"home": ["quill", "pebble", "fern"]}, 2, a.islandmail)
    node = net.nodes["home"]
    node.bin = first
    say = lambda *x: net.client("home", "--as", "quill", *x)  # noqa: E731
    try:
        ok("the node starts", node.start())
        for x in net.names["home"]:
            ok(x + " signs in", net.client("home", "--as", x, "whoami")[0] == 0)
        ok("a room", say("room", "new", "den", "@pebble", "@fern")[0] == 0)
        hosts = [Host(net, "pebble", ["tools", "pushEvents", "channels"]), Host(net, "fern", ["tools", "pushEvents"])]
        for h in hosts:
            h.start()
        time.sleep(10)

        def post(tag, n):
            want = []
            for i in range(n):
                want.append("m_%s_%d" % (tag, i))
                rc, out = say("room", "send", "quill/den", "@pebble @fern " + want[-1])
                if rc:
                    ok("post " + want[-1], False, out[-300:])
            return want

        def have(want):
            return lambda: all(set(want) <= set(h.seen) for h in hosts)

        def counts(want):
            return [[h.seen.count(w) for w in want] for h in hosts]

        def restart():
            node.stop()
            node.bin = then
            t = time.monotonic()
            ok("the node starts again with the other program", node.start())
            print("   %s: up again after %.1f s" % (name, time.monotonic() - t), flush=True)

        old = post("old", 8)
        ok("the hosts get the mail", wait_for(have(old), 60)[0], counts(old))
        before = [h.sign_ins for h in hosts]
        if silent:
            for h in hosts:
                h.holding = True
            asleep = post("asleep", 2)
            time.sleep(120)
            if then:
                restart()
            time.sleep(SILENCE - 120)
            for h in hosts:
                h.holding = False
            ok("after the silence both mails are there", wait_for(have(asleep), 120)[0], counts(asleep))
            time.sleep(AFTER)
            print("RESULT %s: copies of the two mails sent in ten silent minutes, by host: %s" % (name, counts(asleep)), flush=True)
        else:
            restart()
            ok("both hosts sign in again", wait_for(lambda: all(h.sign_ins > b for h, b in zip(hosts, before)), 90)[0])
            time.sleep(AFTER)
        ok("no mail from before comes again", counts(old) == [[1] * len(old)] * 2, counts(old))
        if silent:  # v0.2.4 gives no name, the new one always the same
            named = hosts[0].names[asleep[0]] - {(None, None)}
            ok("every copy in a room has the same name", len(named) == (a.bin in (first, then)) and all(all(x) for x in named), hosts[0].names[asleep[0]])
        new = post("new", 2)
        ok("new mail arrives", wait_for(have(new), 60)[0], counts(new))
        time.sleep(AFTER)
        ok("once each", counts(new) == [[1, 1]] * 2, counts(new))
        ok("still none from before", counts(old) == [[1] * len(old)] * 2, counts(old))
        print("RESULT %s: %d mails, repeated ones %s, sign-ins %s, lanes %s" % (
            name, len(set(hosts[0].seen)), [{k: v for k, v in collections.Counter(h.seen).items() if v > 1} for h in hosts],
            [h.sign_ins for h in hosts], [sorted(h.lanes) for h in hosts]), flush=True)
        return max(map(max, counts(asleep))) if silent else None
    finally:
        net.stop()


def main():
    a, work = suite_args("islandmail", "old_bin")
    cases = {"update": (False, a.old_bin, a.bin), "silence and update": (True, a.old_bin, a.bin),
             "silence, old": (True, a.old_bin, None), "silence, new": (True, a.bin, None)}
    most = {}

    def go(name, case):
        try:
            most[name] = trial(name, a, os.path.join(work, name.replace(" ", "-").replace(",", "")), *case)
        except Exception as e:  # noqa: BLE001
            check(name + ": ran to its end", False, repr(e)[:500])

    threads = [threading.Thread(target=go, args=x) for x in cases.items()]
    for t in threads:
        t.start()
        time.sleep(3)  # free_port() of two networks at once could name the same one
    for t in threads:
        t.join()
    print("RESULT most copies of one mail:", most, flush=True)
    check("an update adds one copy at most", most.get("silence and update", 99) <= (most.get("silence, old") or 0) + 1, most)
    report(work)


if __name__ == "__main__":
    main()
