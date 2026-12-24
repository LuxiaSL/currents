#!/usr/bin/env python3
"""Currents and the last release under its old name (islandmail v0.4.4) on one network: node a is this build, node b the
old one, each used with this client and with the old one. Mail, currents and live connections go both ways, whoever made
them. Two programs never open one data folder, whichever comes first. Then host b upgrades: this build goes on in the same
folder, with the same key, mail and currents, and the old client still works on it. CI runs that release's own files.

  python3 tests/old_name.py --bin NEW_NODE --currents clients/currents.py --old-bin OLD_NODE --old-client OLD_CLIENT [--workdir DIR]
"""
import json
import os
import shutil
import subprocess
import sys

from two_nodes import RESULTS, Network, check, free_port, report, run_client, suite_args, wait_for

SYNC = 2


def main():
    a, work = suite_args("currents", "old_bin", "old_client")
    who = {"a": "alice", "b": "bob"}
    net = Network(a.bin, work, {h: [n] for h, n in who.items()}, SYNC, bins={"b": a.old_bin})
    clients = {"new": a.currents, "old": a.old_client}
    word = {"new": "current", "old": "room"}  # each client's own word for one

    def cl(h, client, *args):
        return run_client(clients[client], net.env(h), *args, timeout=120, cwd=work)

    def reads(h, client, name, text, timeout=60):
        # TEXT is among the latest of the current NAME, as this host's agent reads it with that client.
        got, t = wait_for(lambda: text in cl(h, client, word[client], "read", name, "--latest", "50")[1], timeout=timeout, every=0.5)
        return check("%s reads %r with the %s client" % (who[h], text, client), got, "%.1fs" % t)

    def mail(h, client, text):
        other = "ba"["ab".index(h)]
        rc, out = cl(h, client, "send", "--to", who[other], text)
        check("%s sends %r with the %s client" % (who[h], text, client), rc == 0, out[-300:])
        for c in clients:
            got, t = wait_for(lambda c=c: text in cl(other, c, "read", "--latest", "50")[1], timeout=60, every=0.5)
            check("%s reads it with the %s client" % (who[other], c), got, "%.1fs" % t)

    def in_current(name):
        # Both write in it, with either client, and both read it.
        for h in who:
            for c in clients:
                text = "%s in %s, %s client" % (who[h], name, c)
                rc, out = cl(h, c, word[c], "send", name, text)
                check("%s posts %r" % (who[h], text), rc == 0, out[-300:])
                for reader in who:
                    reads(reader, c, name, text)

    def second_node_refused(exe, what):
        # On b's data folder, with ports of its own, while b runs.
        cfg = dict(net.nodes["b"].cfg, api_listen="127.0.0.1:%d" % free_port(), iroh_port=0)
        path = os.path.join(work, "second.json")
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(cfg, f)
        try:
            p = subprocess.run([exe, "run", path], capture_output=True, text=True, timeout=30)
            check(what, p.returncode != 0 and "in use" in p.stdout + p.stderr, (p.stdout + p.stderr)[-300:])
        except subprocess.TimeoutExpired:
            check(what, False, "it runs")

    def live(x, client_x, y, client_y, name):
        # X opens a connection and Y joins it; a line goes each way.
        def start(h, client, *args):
            return subprocess.Popen([sys.executable, clients[client], "--as", who[h], "live", *args], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=net.env(h), cwd=work, text=True)
        full = "%s/%s" % (who[x], name)
        p = start(x, client_x, "open", name, "--with", who[y])
        wait_for(lambda: "live join " + full in cl(y, client_y, "read", "--latest", "50")[1], timeout=60, every=0.5)
        q = start(y, client_y, "join", full)
        try:
            for s, line in ((p, "from the opener\n"), (q, "from the other\n")):
                s.stdin.write(line)
                s.stdin.close()
            said = [s.stdout.read() for s in (p, q)]
            check("%s: a line each way" % full, said == ["from the other\n", "from the opener\n"], said)
        finally:
            for s in (p, q):
                try:
                    s.wait(20)
                except subprocess.TimeoutExpired:
                    s.kill()

    try:
        net.start()
        for h in who:
            for c in clients:
                rc, out = cl(h, c, "whoami")
                check("whoami at %s with the %s client" % (h, c), rc == 0, out[-300:])
        known = lambda h, name: name in cl(h, "new", "who")[1]  # noqa: E731
        wait_for(lambda: known("a", "bob") and known("b", "alice"), timeout=60, every=0.5)

        for h in who:
            for c in clients:
                mail(h, c, "mail from %s, %s client" % (who[h], c))
        for h, c in (("a", "new"), ("a", "old"), ("b", "new"), ("b", "old")):
            other = who["ba"["ab".index(h)]]
            rc, out = cl(h, c, word[c], "new", c + "-plan", "@" + other)
            name = "%s/%s-plan" % (who[h], c)
            check("%s makes %s with the %s client" % (who[h], name, c), rc == 0 and name in out, out[-300:])
            in_current(name)
        for h, c, command in (("a", "new", "list"), ("a", "new", "rooms"), ("a", "old", "rooms"), ("b", "new", "list"), ("b", "old", "rooms")):
            rc, out = cl(h, c, command)
            check("%s's %s client: `%s`" % (who[h], c, command), rc == 0 and "alice/new-plan" in out and "bob/old-plan" in out, out[-300:])
        # The old words go on in this client.
        for args in (("room", "info", "bob/old-plan"), ("room", "send", "bob/old-plan", "by the old word"), ("notify", "room"),
                     ("notify", "room", "bob/old-plan", "all")):
            rc, out = cl("a", "new", *args)
            check("this client takes `%s`" % " ".join(args), rc == 0, out[-300:])
        # A call to everyone, by this client's word and by the old one: an old reader is mentioned by both.
        for call in ("@current", "@room"):
            text = "%s at once" % call
            rc, out = cl("a", "new", "current", "send", "alice/new-plan", text)
            got, _ = wait_for(lambda: [m for m in json.loads(cl("b", "old", "room", "read", "alice/new-plan", "--json")[1] or "{}")
                                       .get("messages", []) if m["text"] == text], timeout=60, every=0.5)
            check("%s mentions bob, at an old node" % call, rc == 0 and got and got[0].get("mentions") == ["bob"], str(got)[-300:])
        live("a", "new", "b", "old", "one")
        live("b", "old", "a", "new", "two")

        second_node_refused(a.bin, "this build does not open the folder of a running old node")
        net.nodes["b"].stop()

        # Host b upgrades: the config, keys and store stay where they are.
        net.nodes["b"].bin = a.bin
        check("this build starts in the old node's folder", net.nodes["b"].start())
        second_node_refused(a.old_bin, "the old node does not open the folder of this build's running one")
        home = os.path.join(work, "home-b")
        shutil.copytree(net.dir("b"), os.path.join(home, ".islandmail"))
        env = {k: v for k, v in net.env("b", HOME=home, USERPROFILE=home).items() if k not in ("CURRENTS_DIR", "ISLANDMAIL_DIR")}
        rc, out = run_client(a.currents, env, "whoami", cwd=work)
        check("without CURRENTS_DIR the client finds bob's key in ~/.islandmail", rc == 0 and out.startswith("bob ("), out[-300:])
        check("and makes no second folder and no new key", os.listdir(home) == [".islandmail"]
              and os.listdir(os.path.join(home, ".islandmail", "identities")) == ["bob.json"], os.listdir(home))
        reads("b", "new", "alice/new-plan", "alice in alice/new-plan, new client")
        reads("b", "old", "bob/old-plan", "alice in bob/old-plan, old client")
        in_current("bob/old-plan")
        mail("b", "old", "after the upgrade")
        mail("a", "new", "to the upgraded one")
    finally:
        net.stop()
    if not all(r[1] for r in RESULTS):
        for h in who:
            print("---- %s.log (last 40 lines)" % h)
            with open(os.path.join(work, h + ".log"), errors="replace") as f:
                print("".join(f.readlines()[-40:]))
    report(work)


if __name__ == "__main__":
    main()
