import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Loaded as text: the mod folder has no package.json saying these are modules.
const source = readFileSync(new URL("../mods/agent-tasks/logic.js", import.meta.url), "utf8");
const { excerpt, agentState, needsTelling, dropTarget, moveArgs, message, question, sendArgs, promptKeys, canPrompt, currentTasks, groups, shownSpent, steady, duration, noteTitle } =
  await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);

const since = "2026-12-26T21:40:09+01:00", at = Date.parse(since);
const worker = { agent: "claude-code", session: "98f5", terminal: "t7", dir: "/p", since, seen: "aaaa" };
const agent = (status = "working", address = "t7") => ({ address, status, space_name: "shop", tab_name: "fix login" });
const up = (over = {}) => ({ created: at - 5000, pid: 42, argv: ["claude"], ...over });
const world = (over = {}) => ({ agents: [agent()], terminals: { t7: up() }, machine: null, ...over });
const task = (over = {}) => ({ id: 12, title: "Fix login redirect", status: "in_progress", rev: "aaaa", worker, ...over });

test("excerpt removes markdown marks", () => {
  assert.equal(excerpt("## What\n\n- keep the `return_to` param\n- **test** _it_\n1. see [docs](http://x)"),
    "What keep the return_to param test it see docs");
  assert.equal(excerpt("Before\n```sh\nrm x\n```\nafter"), "Before after");
  assert.equal(excerpt("- [ ] one\n- [x] two\n> quoted"), "one two quoted");
  assert.equal(excerpt("snake_case_name and 2 * 3 * 4"), "snake_case_name and 2 * 3 * 4");
  assert.equal(excerpt(""), "");
});

test("excerpt is cut at the limit", () => {
  const cut = excerpt("word ".repeat(100), 50);
  assert.ok(cut.length <= 51 && cut.endsWith("…"));
});

test("a running agent is live, with its place and status", () => {
  const s = agentState(worker, world());
  assert.deepEqual([s.kind, s.terminal, s.label, s.status], ["live", "t7", "shop / fix login", "working"]);
});

test("an agent waiting for the user is blocked", () => {
  assert.equal(agentState(worker, world({ agents: [agent("blocked")] })).kind, "blocked");
});

test("gone: no agent there, or the terminal is newer than the work", () => {
  assert.equal(agentState(worker, world({ agents: [] })).kind, "gone");
  assert.equal(agentState(worker, world({ terminals: { t7: up({ created: at + 60000 }) } })).kind, "gone");
  assert.equal(agentState(worker, world({ terminals: { t7: null } })).kind, "gone");
});

test("gone: another agent runs in the same terminal", () => {
  const mine = { ...worker, pid: "42" };
  assert.equal(agentState(mine, world()).kind, "live");
  assert.equal(agentState(mine, world({ terminals: { t7: up({ pid: 43 }) } })).kind, "gone");
  // Unless it is the same session, resumed there by hand.
  assert.equal(agentState(mine, world({ terminals: { t7: up({ pid: 43, argv: ["claude", "--resume", "98f5"] }) } })).kind, "live");
  assert.equal(agentState(mine, world({ terminals: { t7: up({ pid: null }) } })).kind, "live");
});

test("gone: a shell is in front, although an agent is still listed there", () => {
  for (const argv of [["-zsh"], ["/opt/homebrew/bin/bash", "-li"], ["fish"], ["pwsh"]])
    assert.equal(agentState(worker, world({ terminals: { t7: up({ argv }) } })).kind, "gone", argv[0]);
});

test("checking until the terminal has been looked at", () => {
  assert.equal(agentState(worker, world({ terminals: {} })).kind, "checking");
});

test("terminals are looked up on the space's machine", () => {
  const remote = world({ agents: [agent("idle", "beef/t7")], terminals: { "beef/t7": up() }, machine: "beef" });
  assert.equal(agentState(worker, remote).terminal, "beef/t7");
  assert.equal(agentState(worker, { ...remote, machine: null }).kind, "gone");
});

test("no worker, and who can be resumed", () => {
  assert.equal(agentState(null, world()).kind, "none");
  assert.equal(agentState(worker, world({ agents: [] })).canResume, true);
  assert.equal(agentState({ ...worker, session: undefined }, world({ agents: [] })).canResume, false);
  assert.equal(agentState({ ...worker, agent: "codex" }, world({ agents: [] })).canResume, false);
  assert.equal(agentState({ ...worker, terminal: undefined }, world()).kind, "gone");
});

test("a resumed session is found in its new terminal", () => {
  const there = { agents: [agent("idle", "t9")], resumed: "t9" }, mine = { ...worker, pid: "42" };
  const s = agentState(mine, world({ ...there, terminals: { t9: up({ pid: 77, created: at + 60000 }) } }));
  assert.deepEqual([s.kind, s.terminal, s.status], ["live", "t9", "idle"]);
  assert.equal(agentState(mine, world({ ...there, terminals: { t9: up({ argv: ["bash"] }) } })).kind, "gone");
  assert.equal(agentState(mine, world({ ...there, terminals: {} })).kind, "checking");
  assert.equal(agentState(worker, world({ agents: [], resumed: "t9" })).kind, "gone");
  // The first terminal is still the one while the agent is there.
  assert.equal(agentState(worker, world({ agents: [agent(), agent("idle", "t9")], resumed: "t9" })).terminal, "t7");
});

test("needsTelling", () => {
  assert.equal(needsTelling(task()), false);
  assert.equal(needsTelling(task({ rev: "bbbb" })), true);
  assert.equal(needsTelling(task({ status: "hold" })), true);
  assert.equal(needsTelling(task({ worker: null, rev: "bbbb" })), false);
});

test("currentTasks: what the focused agent is working on, in list order", () => {
  const list = [task({ id: 1, worker: null, status: "open" }), task({ id: 2 }), task({ id: 3, worker: { ...worker, terminal: "t9" } }),
    task({ id: 4, status: "hold" }), task({ id: 5 })];
  const w = world({ agents: [agent(), agent("idle", "t9")], terminals: { t7: up(), t9: up() } });
  const ids = (address, over = {}) => currentTasks(list, (t) => agentState(t.worker, { ...w, ...over }), address).map((t) => t.id);
  assert.deepEqual(ids("t7"), [2, 5]);
  assert.deepEqual(ids("t9"), [3]);
  assert.deepEqual(ids("t1"), []);
  assert.deepEqual(ids(undefined), []);
  // Another agent in that terminal now.
  assert.deepEqual(ids("t7", { terminals: { t7: up({ argv: ["zsh"] }) } }), []);
});

test("groups: the task done last comes first, those without a time at the end", () => {
  const list = [[1, "2026-12-26T10:00:00+01:00"], [2, null], [3, "2026-12-26T09:30:00Z"], [4, "2026-12-25T23:00:00+01:00"], [5, null]]
    .map(([id, done_at]) => ({ id, status: "done", done_at }));
  assert.deepEqual(groups(list).done.map((t) => t.id), [3, 1, 4, 2, 5]);
  assert.deepEqual(list.map((t) => t.id), [1, 2, 3, 4, 5]);
});

test("groups: done tasks come after all others, each group in list order", () => {
  const list = [["done", 1], ["open", 2], ["hold", 3], ["done", 4], ["in_progress", 5]].map(([status, id]) => ({ id, status }));
  const { active, done } = groups(list);
  assert.deepEqual([active.map((t) => t.id), done.map((t) => t.id)], [[2, 3, 5], [1, 4]]);
  assert.deepEqual(groups([]), { active: [], done: [] });
});

test("dropTarget", () => {
  const rows = [{ id: 1, top: 0, height: 50 }, { id: 2, top: 50, height: 100 }, { id: 3, top: 150, height: 50 }];
  assert.deepEqual(dropTarget(rows, -20), { before: 1 });
  assert.deepEqual(dropTarget(rows, 30), { before: 2 });
  assert.deepEqual(dropTarget(rows, 99), { before: 2 });
  assert.deepEqual(dropTarget(rows, 101), { before: 3 });
  assert.deepEqual(dropTarget(rows, 500), { bottom: true });
  assert.equal(dropTarget([], 100), null);
});

test("moveArgs", () => {
  const order = [1, 2, 3];
  assert.deepEqual(moveArgs(3, { before: 1 }, order), ["move", "3", "--before", "1"]);
  // After the last visible one, so hidden done tasks below it do not matter.
  assert.deepEqual(moveArgs(1, { bottom: true }, order), ["move", "1", "--after", "3"]);
  for (const [id, target] of [[2, { before: 2 }], [2, { before: 3 }], [3, { bottom: true }]])
    assert.equal(moveArgs(id, target, order), null);
});

test("messages", () => {
  assert.equal(message("edit", task()), 'The user changed task #12 "Fix login redirect". Run "herdr-tasks show 12" to see it.');
  assert.equal(message("hold", task()), 'The user put task #12 "Fix login redirect" on hold. Stop working on it.');
  assert.equal(message("delete", task()), 'The user deleted task #12 "Fix login redirect". Stop working on it.');
});

test("a message is harmless even if a shell gets it", () => {
  for (const kind of ["edit", "hold", "delete"])
    assert.doesNotMatch(message(kind, task({ title: 'a `touch x` $(rm y) "; rm z; " \\ !!' })).replace(/"[^"]*"/g, ""), /[`$\\!;]/);
  assert.match(message("hold", task({ title: "a `b` $(c)" })), /"a b \(c\)"/);
});

const ask = (kind, state) => {
  const q = question(kind, state, task());
  return q && [q.text, ...q.buttons.map((b) => (b.primary ? "*" : "") + b.label)];
};
const live = agentState(worker, world()), idle = agentState(worker, world({ agents: [agent("idle")] }));
const blocked = agentState(worker, world({ agents: [agent("blocked")] })), gone = agentState(worker, world({ agents: [] }));

test("question for a running agent", () => {
  assert.deepEqual(ask("edit", live), ["shop / fix login is working on this task.", "Back", "Save only", "*Save and tell agent"]);
  assert.deepEqual(ask("edit", idle), ["shop / fix login has this task open.", "Back", "Save only", "*Save and tell agent"]);
  assert.deepEqual(ask("hold", live).slice(1), ["Back", "Hold only", "*Hold and tell agent"]);
  assert.deepEqual(ask("delete", live).slice(1), ["Back", "Delete only", "*Delete and tell agent"]);
});

test("question for an agent that waits for the user", () => {
  assert.deepEqual(ask("edit", blocked), ["shop / fix login is waiting for your answer, so it can't be told now.",
    "Back", "Save and go to agent", "*Save only"]);
  assert.deepEqual(ask("delete", blocked).slice(1), ["Back", "Delete and go to agent", "*Delete only"]);
});

test("nothing to ask without an agent, except before deleting", () => {
  for (const state of [gone, agentState(null, world())]) {
    assert.equal(ask("edit", state), null);
    assert.equal(ask("hold", state), null);
    assert.deepEqual(ask("delete", state), ["Delete #12? This can't be undone.", "Back", "*Delete"]);
  }
});

test("promptKeys types a request without sending it", () => {
  const keys = promptKeys(task());
  const typed = keys.map((k) => (k === "space" ? " " : k.startsWith("shift-") ? k.slice(6).toUpperCase() : k)).join("");
  assert.equal(typed, "Work on task 12. Run herdr-tasks show 12 first.");
  // Only what `terminal.send_key` was tried with, and nothing that would submit it.
  for (const k of keys) assert.match(k, /^([a-z0-9.,-]|space|shift-[a-z])$/);
});

test("canPrompt: a ready agent in front, never one that waits for an answer", () => {
  const now = (status, argv = ["claude"]) => ({ status, argv });
  for (const status of ["idle", "working", "done"]) assert.equal(canPrompt(now(status)), null, status);
  assert.match(canPrompt(now("blocked")), /waiting for your answer/);
  for (const state of [now(null), now("error"), now("idle", ["-zsh"]), now("idle", null), null])
    assert.match(canPrompt(state), /no agent/i);
});

test("sendArgs never types into something that is not a ready agent", () => {
  assert.deepEqual(sendArgs(live, "hi"), ["send", "--json", "--if", "working", "t7", "hi"]);
  // Herdr turns "done" into "idle" once the user looked, the core does not: --if idle would be refused.
  assert.deepEqual(sendArgs(idle, "hi"), ["send", "--json", "t7", "hi"]);
  assert.deepEqual(sendArgs(agentState(worker, world({ agents: [agent("done")] })), "hi"), ["send", "--json", "t7", "hi"]);
  const shell = agentState(worker, world({ agents: [] })), checking = agentState(worker, world({ terminals: {} }));
  for (const state of [blocked, gone, shell, checking, agentState(null, world()), agentState(worker, world({ agents: [agent("error")] }))])
    assert.equal(sendArgs(state, "hi"), null);
});

test("shownSpent ticks only while the agent works", () => {
  const task = { spent: 60, timed: true }, working = { kind: "live", status: "working", since: 0 };
  assert.equal(shownSpent(task, working, 10_000, 15_900), 65);
  assert.equal(shownSpent(task, { ...working, since: null }, 10_000, 15_900), 65);
  assert.equal(shownSpent(task, { ...working, since: 13_000 }, 10_000, 15_900), 62); // began after the load
  const blocked = { kind: "blocked", status: "blocked" };
  assert.equal(shownSpent(task, { ...blocked, since: 9_000 }, 10_000, 15_900), 60);
  assert.equal(shownSpent(task, { ...blocked, since: 14_000 }, 10_000, 15_900), 64); // worked on after the load
  assert.equal(shownSpent(task, { kind: "live", status: "done", since: 14_000 }, 10_000, 15_900), 64);
  assert.equal(shownSpent(task, { kind: "live", status: "idle", since: null }, 10_000, 15_900), 60);
  assert.equal(shownSpent(task, { kind: "gone" }, 10_000, 15_900), 60);
  assert.equal(shownSpent({ spent: 60, timed: false }, working, 10_000, 15_900), 60);
  assert.equal(shownSpent(task, working, 10_000, 9_000), 60); // the computer's clock was set back
  assert.equal(shownSpent({}, working, 10_000, 15_900), 0); // from an older herdr-tasks
});

test("noteTitle: only notes the user has to know of are shown", () => {
  assert.equal(noteTitle("Two tasks had the number 3, one is now #7."), "A task got a new number");
  assert.equal(noteTitle("The time worked on #1 could not be read, so it was not added."), "Time not added");
  assert.equal(noteTitle("Was in progress by claude-code (t7)."), null);
});

test("steady: what is shown does not jump", () => {
  assert.equal(steady(65, 64), 65); // a reload brings whole seconds
  assert.equal(steady(65, 40), 40); // the exact time is a lot less
  assert.equal(steady(65, 70), 70);
  assert.equal(steady(undefined, 60), 60); // nothing shown before
});

test("agentState says since when the agent does what it does", () => {
  assert.equal(agentState(worker, world({ agents: [{ ...agent(), since: 7 }] })).since, 7);
  assert.equal(agentState(worker, world()).since, null);
});

test("duration", () => {
  for (const [s, short, long] of [[0, "", ""], [45, "45s", "45s"], [247, "4m", "4m 07s"], [720, "12m", "12m 00s"],
    [3847, "1h 04m", "1h 04m 07s"], [360000, "100h 00m", "100h 00m 00s"]]) {
    assert.equal(duration(s, false), short);
    assert.equal(duration(s, true), long);
  }
});
