#!/usr/bin/env python3
"""How long a room post takes from one node to the others: four hosts on loopback, throwaway keys.

  python3 tests/delivery_time.py --bin NODE --old-bin OLD_NODE --islandmail clients/islandmail.py [--workdir DIR]

Host "d" runs OLD_NODE. The posts carry a signed `ext` field, as a change in a live room would. Times run from just
before the POST to the event on the reader's open stream, so they include sealing and both nodes' writes, but no
network distance. Not part of run.py: it prints numbers and judges only that everything arrived.
"""
import http.client
import json
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from two_nodes import Network, check, report, req, suite_args, wait_for

HOSTS = "abcd"


def main():
    a, work = suite_args("old_bin", "islandmail")
    net = Network(a.bin, work, {h: ["agent-" + h] for h in HOSTS}, 5, a.islandmail, bins={"d": a.old_bin})
    arrived, ready = {}, {h: threading.Event() for h in HOSTS}

    def listen(h):
        c = http.client.HTTPConnection("127.0.0.1", net.api[h], timeout=120)
        c.request("GET", "/api/stream", headers={"Authorization": "Bearer " + net.token(h)})
        r = c.getresponse()
        while True:
            line = r.fp.readline()
            if not line:
                return
            now = time.perf_counter()
            if line.startswith(b": connected"):
                ready[h].set()
            if line.startswith(b"data: "):
                text = json.loads(line[6:]).get("text") or ""
                arrived[(text.split(" ", 1)[0], h)] = now

    def post(h, tag, size, room, ext=True):
        body = {"room": room, "text": tag + " " + "x" * size}
        if ext:
            body["meta"] = json.dumps({"room": room, "ext": {"live": {"part": "bass", "at": 17}}})
        token = net.token(h)
        start = time.perf_counter()
        status, answer = req("POST", net.api[h], "/api/messages", token, body)
        return tag, h, start, time.perf_counter() - start, status, answer

    def times(title, posts):
        def missing():
            return [(p[0], h) for p in posts for h in HOSTS if h != p[1] and (p[0], h) not in arrived]
        bad = [p for p in posts if p[4] not in (200, 201)]
        check(title + ": every post is taken", not bad, str([(p[4], p[5]) for p in bad[:2]]))
        wait_for(lambda: not missing(), timeout=30)
        check(title + ": every post arrives everywhere", not missing(), str(missing()[:5]))
        for name, readers in (("v0.2.5 readers", "abc"), ("v0.2.1 reader", "d")):
            ms = sorted(1000 * (arrived[(p[0], h)] - p[2]) for p in posts for h in readers
                        if h != p[1] and (p[0], h) in arrived)
            if ms:
                print("   %s, %s: median %.0f ms, 95%% within %.0f, slowest %.0f (%d arrivals)"
                      % (title, name, statistics.median(ms), ms[int(len(ms) * .95) - 1], ms[-1], len(ms)))
        print("   %s: the POST itself: median %.0f ms" % (title, statistics.median(1000 * p[3] for p in posts)))

    try:
        net.start()
        for h in HOSTS:
            net.client(h, "whoami")
        known = lambda h, path: json.dumps(req("GET", net.api[h], path, net.token(h))[1])
        wait_for(lambda: all("agent-" + x in known(h, "/api/agents") for h in HOSTS for x in HOSTS), timeout=40)
        rc, out = net.client("a", "room", "new", "jam", "agent-b", "agent-c", "agent-d")
        check("the room is made", rc == 0, out[-300:])
        room = "agent-a/jam"
        wait_for(lambda: all(room in known(h, "/api/rooms") for h in HOSTS), timeout=30)
        for h in HOSTS:
            threading.Thread(target=listen, args=(h,), daemon=True).start()
        check("every stream is open", all(ready[h].wait(30) for h in HOSTS))

        times("small, one at a time", [(post(HOSTS[i % 4], "s%d" % i, 300, room), time.sleep(.3))[0] for i in range(60)])
        times("8 kB, one at a time", [(post(HOSTS[i % 4], "k%d" % i, 8000, room), time.sleep(.3))[0] for i in range(40)])
        with ThreadPoolExecutor(4) as pool:
            burst = []
            for i in range(10):
                burst += pool.map(lambda h: post(h, "b%d%s" % (i, h), 2000, room), HOSTS)
                time.sleep(.5)
        times("2 kB, four at once", burst)

        # What the old node makes of the field it does not know.
        status, seen = req("GET", net.api["d"], "/api/messages?limit=3", net.token("d"))
        print("   the v0.2.1 node shows:", json.dumps(seen)[:900])
    finally:
        net.stop()
    report(work)


if __name__ == "__main__":
    main()
