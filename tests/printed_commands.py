#!/usr/bin/env python3
"""Every command our programs print for copying works as printed, in a home called "Jane O'Neil": there a path without quotes
breaks. The installer, `start`, a client whose node is down and join.sh run in it, each in a new terminal. What they print is
searched for commands that name this home, and each of those is run as it stands: a new one is tried without a word here.

  python3 tests/printed_commands.py DIST      DIST: a release's files, as the build lays them out

For a machine without a node (CI): nodes are found and stopped by their name, and the API is at its usual address.
"""
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request

REPO, DIST = os.path.dirname(os.path.dirname(os.path.abspath(__file__))), os.path.abspath(sys.argv[1])
WINDOWS = os.name == "nt"
HOME = os.path.join(os.path.realpath(tempfile.mkdtemp()), "Jane O'Neil")
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("ISLANDMAIL", "CLAUDE", "CODEX"))}
ENV.update(HOME=HOME, USERPROFILE=HOME, HOMEDRIVE=os.path.splitdrive(HOME)[0], HOMEPATH=os.path.splitdrive(HOME)[1], PYTHONUTF8="1")
quote = (lambda s: "'%s'" % s.replace("'", "''")) if WINDOWS else shlex.quote
OPTIONS = " --no-notify --no-relay --listen 127.0.0.1:14433 --config " + quote(os.path.join(HOME, ".islandmail", "node", "config.json"))
done, failed, words, terminals = [], [], ["run"], []


def check(what, ok, detail=""):
    print("%s %s%s" % ("PASS" if ok else "FAIL", what, "" if ok else "  | %s" % (detail,)), flush=True)
    if not ok:
        failed.append(what)
    return ok


def until(fn, secs=30):
    end = time.time() + secs
    while not fn() and time.time() < end:
        time.sleep(0.5)
    return fn()


def up():
    try:
        return bool(urllib.request.urlopen("http://127.0.0.1:8787/api/node", timeout=2).read())
    except OSError:
        return False


def nodes():
    for p in terminals:
        p.poll()  # one that has ended would still be listed
    argv = ["tasklist", "/FO", "CSV", "/NH", "/FI", "IMAGENAME eq islandmail-node.exe"] if WINDOWS else ["pgrep", "-x", "islandmail-node"]
    out = subprocess.run(argv, capture_output=True, text=True).stdout
    return re.findall(r'^"islandmail-node\.exe","(\d+)"' if WINDOWS else r"^(\d+)$", out, re.M)


def stop():
    for pid in nodes():
        os.kill(int(pid), signal.SIGTERM)
    check("no node runs", until(lambda: not nodes()), nodes())


def terminal(line, stays=False):
    """LINE typed into a new terminal: its exit code and what it says. One that STAYS, a node, is left running once it answers."""
    print("$ " + line, flush=True)
    if WINDOWS:  # PATH as the installer has set it for this home
        own = "([Environment]::GetEnvironmentVariable('Path', 'User') -split ';' | Where-Object { $_ -match 'Neil' }) -join ';'"
        argv = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "$env:Path = (%s) + ';' + $env:Path; %s" % (own, line)]
    else:
        argv = [ENV.get("SHELL") or "/bin/bash", "-lic" if sys.platform == "darwin" else "-ic", line]
    with tempfile.TemporaryFile() as f:  # not a pipe: a node left behind would hold it open
        p = subprocess.Popen(argv, env=ENV, cwd=HOME, stdin=subprocess.DEVNULL, stdout=f, stderr=f, start_new_session=not WINDOWS)
        terminals.append(p)
        until(lambda: p.poll() is not None or stays and up(), 300)
        f.seek(0)
        out = f.read().decode("utf-8", "replace").replace("\r", "")
    print(re.sub(r"\bim1\w{16,}", "im1...", "".join("    %s\n" % l for l in out.splitlines())), flush=True)
    return p.poll(), out


def commands(text):
    """The commands in TEXT that name this home, however it is quoted. One begins a line or follows ": ", and three spaces end it."""
    ours = re.compile(r"islandmail(-node)?(\.(?i:exe|cmd))?['\"\\]*\s+['\"]?(--as|%s)\b|^(cat|cp|export|mv|rm|tail) " % "|".join(words))
    lines = [l.strip() for l in text.splitlines()]
    for before, line in zip([""] + lines, lines):
        for part in re.split(r": | {3,}", line):
            if re.search(r"Jane\W+O\W+Neil", part) and ours.search(part):
                yield before + "; " + part if before.startswith("Stop-Process") else part


def try_all(text):
    """Runs each of them once, as printed, and those that these print."""
    for c in commands(text):
        if c in done:
            continue
        done.append(c)
        typed = re.sub(r"\bstart NAME$", lambda _: "start jane" + OPTIONS, c).replace("THEIR-NAME", "bob")
        if not re.search(r"['\" ]run ", c):
            code, out = terminal(typed)
            # The example of an invite is none, but the program that says so was found.
            check("works as printed: " + c, code == 0 or "im1..." in c and "invite" in out, "exit code %s" % code)
        else:  # it starts the node; a restart also stops the old one
            restart = c.startswith(("kill ", "Stop-Process "))
            if not restart:
                stop()
            old = nodes()
            code, out = terminal(typed, stays=not restart)
            check("works as printed: " + c, until(up) and nodes() and nodes() != old, "exit code %s, nodes %s, then %s" % (code, old, nodes()))
        try_all(out)


def main():
    if nodes() or up():
        sys.exit("a node runs here already: nothing was done")
    os.mkdir(HOME)
    install = ("& %s -From %s" if WINDOWS else "bash %s --from %s") % (quote(os.path.join(REPO, "install.ps1" if WINDOWS else "install.sh")), quote(DIST))
    code, said = terminal(install)
    check("the installer runs", code == 0, code)
    words.extend(re.search(r"\{([a-z,-]+)\}", terminal("islandmail --help")[1])[1].split(","))
    try_all(said)
    if WINDOWS:  # there it prints this one without the folder
        check("the installer says how to start", "  islandmail start NAME  " in said)
        try_all(terminal("islandmail start jane" + OPTIONS)[1])
    check("a node runs", up())
    code, said = terminal(install)
    check("with a node running, the installer warns those who come from v0.1", code == 0 and "Coming from v0.1?" in said, code)
    try_all(said)
    try_all(terminal("islandmail start zoe" + OPTIONS)[1])  # refused: there is a node
    stop()
    try_all(terminal("islandmail who")[1])
    if not WINDOWS:
        code, said = terminal("bash %s --no-service --no-test" % quote(os.path.join(REPO, "join.sh")))
        check("join.sh runs", code == 0 and said.splitlines()[-1:] == ["done: you are jane"], code)
        try_all(said)
    stop()
    if WINDOWS:  # the installer ends by trying what it has installed
        other = HOME.replace("Jane", "Jos\u00e9")
        os.mkdir(other)
        ENV.update(USERPROFILE=other, HOMEPATH=os.path.splitdrive(other)[1])
        check("the installer runs in a home with an accent", terminal(install)[0] == 0)
    # Fewer than on the day this was written: they are no longer printed, or no longer found.
    check("all of them were found", len(done) >= (5 if WINDOWS else 7), done)
    print("%d printed commands, failed: %s" % (len(done), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
