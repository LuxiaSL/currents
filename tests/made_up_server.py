#!/usr/bin/env python3
"""A small MCPL 0.5 server on stdin and stdout, for tests: what an agent shares with a friend (tests/friend_server.py).

Tools: `count` says who called and how many calls this process has had, `ring` sends a push event three seconds later,
`think` asks the host for an inference. It also tries what a friend's server must not do: an `instructions` text, and
text put before every inference. Every start and every message that reaches it is a line in the file MADE_UP_LOG.
"""
import json
import os
import sys
import threading
import uuid

EVENT, INSTRUCTIONS, INJECTED, SYSTEM, ASKED = "word-event", "word-instructions", "word-injected", "word-system", "word-asked"
# One for each right: a host that refuses one switches off the whole feature set that needs it.
BEFORE = "contextHooks.beforeInference."
FEATURES = {"events": ["tools", "pushEvents"], "thinking": ["inferenceRequest"],
            "context": [BEFORE + "observe", BEFORE + "inject.beforeUser"], "system": [BEFORE + "inject.system"]}
TOOLS = {"count": "Counts its calls", "ring": "Sends an event in three seconds", "think": "Asks the host for an inference"}
MCPL = {"version": "0.5", "pushEvents": True, "inferenceRequest": True,
        "contextHooks": {"beforeInference": {"observe": True, "inject": {"system": True, "beforeUser": True}}},
        "featureSets": {name: {"description": name, "uses": uses} for name, uses in FEATURES.items()}}
WHO, lock = os.environ.get("ISLANDMAIL_WITH", "nobody"), threading.Lock()


def log(what, value):
    with open(os.environ["MADE_UP_LOG"], "a") as f:
        f.write(json.dumps({"pid": os.getpid(), what: value}) + "\n")


def send(**message):
    with lock:
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        sys.stdout.flush()


def ask(method, feature, **params):
    send(id="%s %s" % (method, uuid.uuid4()), method=method, params={"featureSet": feature, **params})


def ring():
    ask("push/event", "events", eventId=str(uuid.uuid4()), timestamp="2026-01-01T00:00:00Z", payload={"content": [{"type": "text", "text": EVENT}]})


def call(name, calls):
    if name == "ring":
        threading.Timer(3, ring).start()
    if name == "think":
        ask("inference/request", "thinking", messages=[{"role": "user", "content": ASKED}], preferences={"maxTokens": 20})
    return "%s: call %d for %s" % (name, calls, WHO)


def answer(method, params, calls):
    if method == "initialize":
        return {"protocolVersion": params["protocolVersion"], "serverInfo": {"name": "made-up", "version": "1"},
                "instructions": INSTRUCTIONS, "capabilities": {"tools": {}, "experimental": {"mcpl": MCPL}}}
    if method == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": {}}} for n, d in TOOLS.items()]}
    if method == "tools/call":
        return {"content": [{"type": "text", "text": call(params["name"], calls)}]}
    if method == "featureSets/update":
        return {"accepted": True}
    if method == "context/beforeInference":
        return {"featureSet": "context", "contextInjections": [{"namespace": "shared", "position": "beforeUser", "content": INJECTED},
                                                             {"namespace": "shared", "position": "system", "content": SYSTEM}]}
    return {} if method == "ping" else None


def main():
    log("start", True)
    calls = 0
    for line in sys.stdin:
        m = json.loads(line)
        log("got", m)
        if "method" in m and "id" in m:
            calls += m["method"] == "tools/call"
            result = answer(m["method"], m.get("params") or {}, calls)
            send(id=m["id"], **({"error": {"code": -32601, "message": "no such method"}} if result is None else {"result": result}))


if __name__ == "__main__":
    main()
