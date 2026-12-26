// Everything that leaves the mod: the herdr-tasks CLI, and Herdr's agents.
// `where` is { cwd, on }: a directory, and the machine it is on (null for this one).

import { agents, exec, focused, hc, notify, run, spaces, terminals } from "herdr";
import { agentState, canPrompt, message, promptKeys, sendArgs } from "./logic.js";

// Runs one command and returns its JSON. Throws { code, message, line }; code 127 when
// the program is not there.
export async function tasks([command, ...args], where) {
  let result;
  try {
    result = await exec("herdr-tasks", [command, "--json", ...args], { cwd: where.cwd, on: where.on });
  } catch (error) {
    const text = String(error?.message ?? error);
    throw { code: /not found|no such file|os error 2/i.test(text) ? 127 : 1, message: text };
  }
  let reply = null;
  try { reply = JSON.parse(result.stdout); } catch {}
  if (reply?.error) throw reply.error;
  if (result.code === 0 && reply) {
    // Repairs, such as a repeated number that was given out again.
    for (const note of reply.notes ?? []) if (/^Two tasks/.test(note)) notify({ title: "A task got a new number", body: note, level: "warning" });
    return reply;
  }
  const text = (result.stderr || result.stdout).trim();
  throw { code: result.code === 127 || /command not found/i.test(text) ? 127 : result.code || 1, message: text || "herdr-tasks failed." };
}

// Panels wait on this to reload after a change made in an overlay.
let wake, waiting;
const arm = () => { waiting = new Promise((resolve) => { wake = resolve; }); };
arm();
export const nextChange = () => waiting;
export function changed() {
  const done = wake;
  arm();
  done();
}

const address = (terminal, on) => (on ? `${on}/${terminal}` : terminal);

// A terminal started as `claude --resume <session>`, by Resume or by hand.
function resumedTerminal(worker, on) {
  if (!worker?.session) return undefined;
  const live = agents();
  return terminals().find((t) => (t.address.includes("/") ? t.address.split("/")[0] : null) === (on ?? null)
    && t.argv?.includes(worker.session) && live.some((a) => a.address === t.address))?.address;
}

// What runs in the worker's terminals now: address -> { created, pid, argv }, null when
// there is no such terminal. Addresses that could not be asked about are missing.
export async function look(worker, on) {
  const found = {}, ask = [worker?.terminal && address(worker.terminal, on), resumedTerminal(worker, on)];
  await Promise.all([...new Set(ask.filter(Boolean))].map(async (terminal) => {
    try {
      const r = await hc(["get", terminal, "--json"]);
      if (r.code === 3) found[terminal] = null;
      if (r.code !== 0) return;
      const t = JSON.parse(r.stdout);
      found[terminal] = { created: t.created_ms ?? 0, pid: t.foreground?.pid ?? null, argv: t.foreground?.argv ?? null };
    } catch {}
  }));
  return found;
}

export function stateOf(task, where, seen) {
  return agentState(task?.worker, { agents: agents(), machine: where.on, terminals: seen ?? {}, resumed: resumedTerminal(task?.worker, where.on) });
}

export async function freshState(task, where) {
  return stateOf(task, where, await look(task?.worker, where.on));
}

export function jump(state) {
  run("agent.focus", { terminal: state.terminal });
}

// The agent in the focused pane, or null.
export function focusedAgent() {
  const terminal = focused()?.terminal;
  return terminal ? agents().find((a) => a.address === terminal) ?? null : null;
}

// Types a request to work on the task into an agent's prompt and goes there. Not sent: the
// person reads it and presses Enter. Asks for the status right before typing.
export async function prefill(task, terminal) {
  let why;
  try {
    const r = await hc(["get", terminal, "--json"]);
    const t = r.code === 0 ? JSON.parse(r.stdout) : null;
    why = canPrompt(t && { status: t.status?.state ?? null, argv: t.foreground?.argv ?? null });
    if (!why) {
      const typed = await hc(["keys", terminal, ...promptKeys(task)]);
      if (typed.code !== 0) why = (typed.stderr || typed.stdout).trim() || "hc keys failed.";
    }
  } catch (error) {
    why = error?.message ?? String(error);
  }
  if (why) notify({ title: `Couldn't hand over #${task.id}`, body: why, level: "warning" });
  run("agent.focus", { terminal });
}

export function resume(worker) {
  const space = spaces().find((s) => s.active);
  run("tab.new", { ...(space ? { space: space.id } : {}), folder: worker.dir, argv: ["claude", "--resume", worker.session] });
}

// Telling an agent can take a minute: hc waits while the user has a draft in that terminal.
// So it is handed to the panel, which stays when a dialog closes.
const outbox = [];
export const telling = new Set(); // task ids per folder and machine
export const tellKey = (task, where) => JSON.stringify([where.on ?? null, where.cwd, task.id]);

export function tellLater(kind, task, where) {
  if (telling.has(tellKey(task, where))) return;
  telling.add(tellKey(task, where));
  outbox.push({ kind, task, where });
  changed();
}

// The panel calls this after every change; `cx` is the panel's.
export function deliver(cx) {
  for (const { kind, task, where } of outbox.splice(0))
    cx.spawn(async (cx) => {
      let why;
      try {
        why = await tell(kind, task, where);
      } finally {
        telling.delete(tellKey(task, where));
      }
      if (why) notify({ title: "The agent could not be told", body: `#${task.id} ${task.title}: ${why}`, level: "warning" });
      changed();
      cx.notify();
    });
}

// Returns null, or why the agent could not be told.
async function tell(kind, task, where) {
  const state = await freshState(task, where), args = sendArgs(state, message(kind, task));
  if (!args) return state.kind === "blocked" ? "it is waiting for your answer." : "it is not running any more.";
  try {
    const r = await hc(args);
    if (r.code !== 0) {
      let why = null;
      try { why = JSON.parse(r.stderr || r.stdout).error.message; } catch {}
      return why ?? ((r.stderr || r.stdout).trim() || "hc send failed.");
    }
    if (kind !== "delete") await tasks(["told", String(task.id)], where);
    return null;
  } catch (error) {
    return error?.message ?? String(error);
  }
}

// A change that was asked about with question(): makes it, then does what was chosen.
export async function carryOut(choice, kind, args, task, where) {
  const reply = await tasks(args, where);
  if (choice === "tell") tellLater(kind, { ...task, title: reply.task.title }, where);
  changed();
  if (choice === "go") {
    const state = await freshState(task, where);
    if (state.terminal) jump(state);
  }
  return reply;
}
