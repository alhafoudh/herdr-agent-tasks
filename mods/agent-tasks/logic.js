// Decisions without any UI, so they can be tested outside Herdr. Imports nothing.

// A description as one plain line for the list.
export function excerpt(markdown, max = 200) {
  const text = (markdown ?? "")
    .replace(/^ {0,3}(```|~~~)[\s\S]*?(^ {0,3}\1.*$|$(?![\s\S]))/gm, "")
    .replace(/^\s*(#{1,6}\s+|>\s?)+/gm, "")
    .replace(/^\s*([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?/gm, "")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/(\*\*|__)(?=\S)(.+?)(?<=\S)\1/g, "$2")
    .replace(/(^|[^\w*])([*_])(?=[^\s*_])(.+?)(?<=[^\s*_])\2(?![\w*])/g, "$1$3")
    .replace(/`/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return text.length > max ? `${text.slice(0, max).trimEnd()}…` : text;
}

// What is behind a task's worker now. `world`: agents() of Herdr, `terminals` (address ->
// { created, pid, argv } of what runs in front there, null when there is no such terminal,
// missing while unknown), the machine of the space, and `resumed`, a terminal started to
// resume the worker's session.
export function agentState(worker, world) {
  if (!worker) return { kind: "none", canResume: false };
  const canResume = Boolean(worker.session) && worker.agent === "claude-code";
  const first = worker.terminal && (world.machine ? `${world.machine}/${worker.terminal}` : worker.terminal);
  for (const terminal of [first, world.resumed]) {
    const agent = terminal && world.agents.find((a) => a.address === terminal);
    if (!agent) continue;
    const now = world.terminals[terminal];
    if (now === undefined) return { kind: "checking", terminal, label: place(agent), canResume };
    if (!now || !isWorker(worker, now, terminal === first)) continue;
    return { kind: agent.status === "blocked" ? "blocked" : "live", terminal, label: place(agent), status: agent.status, since: agent.since ?? null, canResume };
  }
  return { kind: "gone", canResume };
}

function isShell(argv) {
  const program = (argv?.[0] ?? "").split("/").pop().replace(/^-/, "");
  return /^(ba|z|fi|da|k|tc|c|nu)?sh$|^(nu|pwsh|powershell|elvish|xonsh)$/.test(program);
}

// The same address can later hold a plain shell or another agent.
function isWorker(worker, now, first) {
  // Herdr can still list an agent that was started from a nested shell and has quit.
  if (isShell(now.argv)) return false;
  if (!first || (worker.session && now.argv?.includes(worker.session))) return true;
  if (worker.pid && now.pid && String(now.pid) !== String(worker.pid)) return false;
  return now.created <= Date.parse(worker.since) + 1000; // `since` is in whole seconds
}

function place(agent) {
  return agent.tab_name ? `${agent.space_name} / ${agent.tab_name}` : agent.space_name;
}

// The agent has an older version of the task, or doesn't know it is on hold.
export function needsTelling(task) {
  return Boolean(task.worker) && (task.status === "hold" || task.worker.seen !== task.rev);
}

// Done tasks are shown below all others, the one done last first. In the file they keep
// their place, so opening one again puts it back where it was.
export function groups(list) {
  const when = (t) => Date.parse(t.done_at ?? "") || 0; // 0: marked done by hand, without a time
  return { active: list.filter((t) => t.status !== "done"), done: list.filter((t) => t.status === "done").sort((a, b) => when(b) - when(a)) };
}

// The tasks the agent in terminal `address` is working on. `stateOf` gives a task's agentState.
export function currentTasks(list, stateOf, address) {
  return address ? list.filter((t) => t.status === "in_progress" && t.worker && stateOf(t).terminal === address) : [];
}

// Whether a task's time goes up now: its clock is on and its agent works.
export function ticking(task, state) {
  return Boolean(task.timed) && state.kind === "live" && state.status === "working";
}

// The seconds to show for a task that was loaded at `loadedAt`. Times are in milliseconds.
export function shownSpent(task, state, loadedAt, now) {
  const since = state.since ?? 0;
  // An agent that stopped after the load worked until then.
  const more = ticking(task, state) ? now - Math.max(loadedAt, since) : task.timed ? since - loadedAt : 0;
  return (task.spent ?? 0) + Math.floor(Math.max(0, more) / 1000);
}

// The same after `before` was shown: a reload brings whole seconds, which must not take it
// back by one.
export function steady(before, spent) {
  return before > spent && before - spent <= 2 ? before : spent;
}

// The title to show a note from herdr-tasks under, or null for one the user need not see.
export function noteTitle(note) {
  if (/^Two tasks/.test(note)) return "A task got a new number";
  return /could not be read/.test(note) ? "Time not added" : null;
}

// "1h 04m 07s", or without the seconds from one minute on. Nothing for no time.
export function duration(seconds, withSeconds) {
  const two = (n) => String(n).padStart(2, "0"), h = Math.floor(seconds / 3600), m = Math.floor(seconds / 60) % 60, s = seconds % 60;
  if (!seconds) return "";
  if (seconds < 60) return `${s}s`;
  return (h ? `${h}h ${two(m)}m` : `${m}m`) + (withSeconds ? ` ${two(s)}s` : "");
}

// Where a dragged row would land. `rows` are the visible ones, top to bottom; null
// while they have not been measured.
export function dropTarget(rows, y) {
  if (!rows.length) return null;
  const next = rows.find((r) => y < r.top + r.height / 2);
  return next ? { before: next.id } : { bottom: true };
}

// The CLI arguments for that, or null when the order stays the same.
export function moveArgs(id, target, order) {
  const from = order.indexOf(id);
  const to = target.bottom ? order.length : order.indexOf(target.before);
  if (to === from || to === from + 1) return null;
  return target.bottom
    ? ["move", String(id), "--after", String(order[order.length - 1])]
    : ["move", String(id), "--before", String(target.before)];
}

export function message(kind, task) {
  // Nothing a shell would act on, in case the agent quits just before this arrives.
  const name = `task #${task.id} "${task.title.replace(/["`$\\!]/g, "")}"`;
  if (kind === "hold") return `The user put ${name} on hold. Stop working on it.`;
  if (kind === "delete") return `The user deleted ${name}. Stop working on it.`;
  return `The user changed ${name}. Run "herdr-tasks show ${task.id}" to see it.`;
}

// What to ask before a change that the task's agent should know about. Button ids:
// back, only (just the change), tell (change, then message), go (change, then jump).
export function question(kind, state, task) {
  const verb = { edit: "Save", hold: "Hold", delete: "Delete" }[kind];
  const back = { id: "back", label: "Back" };
  if (state.kind === "live")
    return {
      text: `${state.label} ${state.status === "working" ? "is working on this task" : "has this task open"}.`,
      buttons: [back, { id: "only", label: `${verb} only` }, { id: "tell", label: `${verb} and tell agent`, primary: true }],
    };
  if (state.kind === "blocked")
    return {
      text: `${state.label} is waiting for your answer, so it can't be told now.`,
      buttons: [back, { id: "go", label: `${verb} and go to agent` }, { id: "only", label: `${verb} only`, primary: true }],
    };
  if (kind === "delete")
    return { text: `Delete #${task.id}? This can't be undone.`, buttons: [back, { id: "only", label: "Delete", primary: true }] };
  return null;
}

// A request to work on a task, as keys for `hc keys`: typed into the agent's prompt without
// Enter. Those are only letters, digits and a little punctuation, so the task's title,
// quotes and # can't be part of it.
export function promptKeys(task) {
  return [...`Work on task ${task.id}. Run herdr-tasks show ${task.id} first.`]
    .map((c) => (c === " " ? "space" : /[A-Z]/.test(c) ? `shift+${c.toLowerCase()}` : c));
}

// Why nothing can be typed into a terminal now, or null when it can. `now` is what runs in
// front there: { status, argv }. A blocked agent would take the keys as its answer.
export function canPrompt(now) {
  if (now?.status === "blocked") return "It is waiting for your answer. Answer it first.";
  return now?.argv && !isShell(now.argv) && ["idle", "working", "done"].includes(now.status) ? null : "There is no agent in that terminal.";
}

// Arguments for hc, or null when a message could land in the wrong place: a shell would
// run it as a command, a blocked agent could take it as an answer. Never --force.
export function sendArgs(state, text) {
  if (state.kind !== "live") return null;
  if (state.status === "working") return ["send", "--json", "--if", "working", state.terminal, text];
  // No --if for these: Herdr shows a done agent as idle once the user has looked at it, but
  // for hc it stays done, which --if can't name. hc itself refuses a blocked agent.
  return state.status === "idle" || state.status === "done" ? ["send", "--json", state.terminal, text] : null;
}
