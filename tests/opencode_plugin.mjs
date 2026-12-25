#!/usr/bin/env node
// The OpenCode plugin's own behaviour against a fake OpenCode and a fake Currents client. No OpenCode, node or network.
//
//   node tests/opencode_plugin.mjs clients/opencode-currents/index.js
//
// Prints one "ok"/"FAIL" line per check and exits 1 when any check fails. The bridge itself is tested against a fake node
// in tests/client.py (opencode).
import { appendFileSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, unlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const work = mkdtempSync(join(tmpdir(), "currents-opencode-"));
process.on("exit", () => rmSync(work, { recursive: true, force: true }));
let failures = 0;

function check(name, ok, detail = "") {
	console.log(`${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : `\n     ${typeof detail === "string" ? detail : JSON.stringify(detail)}`}`);
	if (!ok) failures++;
}

async function until(cond, ms = 5_000) {
	const end = Date.now() + ms;
	let value = cond();
	while (!value && Date.now() < end) {
		await new Promise((r) => setTimeout(r, 25));
		value = cond();
	}
	return value;
}

// The fake client logs what it is told. As a bridge it passes on the lines the test appends to `say`; as `mcp` it has one
// tool, which answers with its arguments and session.
const log = join(work, "client.log"), say = join(work, "say"), client = join(work, "fake-client.mjs");
writeFileSync(say, "");
writeFileSync(client, `
import { appendFileSync, readFileSync } from "node:fs";
import { createInterface } from "node:readline";
const args = process.argv.slice(2), session = process.env.CURRENTS_SESSION;
const record = (entry) => appendFileSync(${JSON.stringify(log)}, JSON.stringify({ pid: process.pid, ...entry }) + "\\n");
const put = (value) => process.stdout.write(JSON.stringify(value) + "\\n");
const lines = createInterface({ input: process.stdin });
if (args.includes("bridge")) {
	record({ start: args, session, as: process.env.CURRENTS_AS });
	let done = readFileSync(${JSON.stringify(say)}, "utf8").length;
	setInterval(() => {
		const all = readFileSync(${JSON.stringify(say)}, "utf8");
		process.stdout.write(all.slice(done));
		done = all.length;
	}, 20);
	lines.on("line", (line) => {
		const message = JSON.parse(line);
		record({ told: message });
		if (message.type === "child") put({ type: "done", n: message.n });
	}).on("close", () => { record({ end: true }); process.exit(0); });
} else lines.on("line", (line) => {
	const { id, method, params } = JSON.parse(line);
	if (method === "initialize") put({ id, result: {} });
	else if (method === "tools/list") put({ id, result: { tools: [{ name: "send", description: "Send", inputSchema: { type: "object", properties: { text: { type: "string" } } } }] } });
	else if (params.arguments.text === "bad") put({ id, result: { isError: true, content: [{ type: "text", text: "nobody there" }] } });
	else put({ id, result: { content: [{ type: "text", text: JSON.stringify({ session, pid: process.env.CURRENTS_SESSION_PID, args: params.arguments }) }] } });
});
`);
const entries = () => (existsSync(log) ? readFileSync(log, "utf8").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l)) : []);
const told = (type, session) => entries().filter((e) => e.told?.type === type && (!session || e.told.session === session)).map((e) => e.told);
const bridges = () => entries().filter((e) => e.start);
const emit = (event) => appendFileSync(say, `${JSON.stringify(event)}\n`);

const folder = join(work, "plugins", "currents"), file = join(folder, "index.js");
mkdirSync(folder, { recursive: true });
copyFileSync(resolve(process.argv[2] ?? "clients/opencode-currents/index.js"), file);
writeFileSync(join(folder, "package.json"), '{"type":"module"}');
writeFileSync(join(folder, "config.json"), JSON.stringify({ name: "moss", python: process.execPath, client, url: "http://127.0.0.1:1", dir: work }));
process.env.CURRENTS_AS = "comet"; // of whoever started the server: not the sessions'
const plugin = (await import(pathToFileURL(file).href)).default;

// A fake OpenCode: its sessions, one context for each open folder.
const sessions = { ses_a: { location: { directory: "/a" } }, ses_b: { location: { directory: "/b" } }, ses_kid: { parentID: "ses_a" }, ses_old: { time: { archived: 1 } } };
const inbox = [];
let refuse = 0;
function open() {
	const ctx = { options: {}, hooks: {}, tools: {}, events: [] };
	let wake = () => {};
	ctx.fire = (type, data) => { ctx.events.push({ type, data }); wake(); };
	ctx.session = {
		get: async ({ sessionID }) => { if (!sessions[sessionID]) throw new Error("no such session"); return { id: sessionID, ...sessions[sessionID] }; },
		synthetic: async (message) => { if (refuse-- > 0 || !sessions[message.sessionID]) throw new Error("refused"); inbox.push(message); },
		hook: async (name, run) => { ctx.hooks[name] = run; },
	};
	ctx.tool = {
		transform: async (run) => run({ namespace() {}, add: (tool) => (ctx.tools[tool.name] = tool) }),
		hook: async (name, run) => { ctx.hooks[name] = run; },
	};
	ctx.event = {
		async *subscribe({ signal }) {
			while (!signal.aborted) {
				while (ctx.events.length) yield ctx.events.shift();
				await new Promise((r) => { wake = r; signal.addEventListener("abort", r); });
			}
		},
	};
	return ctx;
}

const a = open(), b = open();
const closeA = await plugin.setup(a), closeB = await plugin.setup(b);
check("two open folders share one waiter", await until(() => bridges().length === 1) && bridges().length === 1, bridges());
check("the waiter acts for no session and no other name", bridges()[0].session === undefined && bridges()[0].as === undefined && bridges()[0].start.join(" ") === "--as moss notify bridge --sessions opencode", bridges()[0]);

emit({ type: "known", sessions: ["ses_b", "ses_gone", "ses_old", "ses_kid"] });
check("after a start the named sessions are served", await until(() => told("open", "ses_b").length === 1), told("open"));
check("not a deleted, an archived one or a sub-agent", told("open").length === 1 && told("open")[0].dir === "/b" && told("open")[0].take === false, told("open"));

const call = (ctx, sessionID, input) => ctx.tools.send.execute(input, { sessionID });
let answer = JSON.parse((await call(a, "ses_a", { text: `"it's" $HOME` })).content);
check("a tool acts for the session that calls it", answer.session === "opencode:ses_a" && answer.pid === String(process.pid) && answer.args.text === `"it's" $HOME`, answer);
answer = JSON.parse((await call(a, "ses_kid", { text: "x" })).content);
check("a sub-agent's tool acts for the main session", answer.session === "opencode:ses_a", answer);
check("a tool's failure is one for the agent too", await call(a, "ses_a", { text: "bad" }).then(() => false, (e) => e.message === "nobody there"));
check("no sub-agent is served", told("open", "ses_kid").length === 0);

await a.hooks["execute.before"]({ tool: "shell", sessionID: "ses_kid" });
check("a sub-agent's shell: said whose it is before the command runs", told("child", "ses_kid")[0]?.of === "ses_a", told("child"));
a.fire("session.viewed", { sessionID: "ses_a" });
check("a session somebody looks at may have the computer's name", await until(() => told("open", "ses_a").some((m) => m.take && m.front)), told("open", "ses_a"));

emit({ type: "mail", session: "ses_b", batch: "b1", name: "moss.pickle", ids: ["m1"], text: "notice" });
check("a notice goes into its session, then the ack", await until(() => told("ack", "ses_b").length === 1) && inbox.length === 1 && inbox[0].sessionID === "ses_b" && inbox[0].text === "notice", inbox);
emit({ type: "mail", session: "ses_b", batch: "b1", name: "moss.pickle", ids: ["m1"], text: "notice" });
await until(() => inbox.length === 2);
check("the same batch has the same message ID", inbox[0].id === inbox[1]?.id && inbox[0].id.startsWith("msg_"), inbox.map((m) => m.id));
refuse = 1;
emit({ type: "mail", session: "ses_b", batch: "b2", name: "moss.pickle", ids: ["m2"], text: "later" });
check("a notice OpenCode refuses goes back", await until(() => told("nack", "ses_b").length === 1), told("nack"));
delete sessions.ses_b;
emit({ type: "mail", session: "ses_b", batch: "b2", name: "moss.pickle", ids: ["m2"], text: "later" });
check("a session that is gone is no longer served", await until(() => told("close", "ses_b").length === 1), told("close"));

closeB();
await new Promise((r) => setTimeout(r, 150));
check("an unloaded folder leaves the waiter running", !entries().some((e) => e.end));
process.kill(bridges()[0].pid, "SIGKILL");
check("a waiter that died is started again, with its sessions", await until(() => bridges().length === 2 && told("open", "ses_a").at(-1)?.take === true), bridges());
unlinkSync(file);
closeA();
check("notify off (the file is gone) ends the waiter", await until(() => entries().some((e) => e.end)));
process.exit(failures ? 1 : 0);
