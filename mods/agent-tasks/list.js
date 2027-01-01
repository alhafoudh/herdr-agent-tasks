// The panel: the task list of the focused pane's folder.

import { div } from "gpui-kit";
import { v_flex, h_flex, ScrollHandle } from "gpui-base";
import { checking, focused, layout, notify, openOverlay, panes, settings, spaces, theme, watchFolder, window } from "herdr";
import { changed, deliver, focusedAgent, jump, look, nextChange, prefill, resume, stateOf, tasks, tellKey, tellLater, telling } from "./api.js";
import { currentTasks, dropTarget, duration, excerpt, groups, moveArgs, needsTelling, shownSpent, steady, ticking } from "./logic.js";
import { openMenu } from "./menu.js";
import { agentWord, button, dot, icon, iconButton, statusIcon, stop } from "./ui.js";

const POLL = 5000;

// The focused pane's folder and machine, as in Herdr's Changes panel.
function here() {
  const space = spaces().find((s) => s.active), f = focused();
  const pane = f?.pane ? panes().find((p) => p.pane === f.pane) : null;
  const on = f?.pane === null ? (f.terminal?.includes("/") ? f.terminal.split("/")[0] : null) : space?.machine ?? null;
  const cwd = pane?.cwd || f?.cwd || space?.folder;
  return cwd ? { cwd, on } : null;
}

// Whether this mod's block is on screen: no hidden ancestor, the active child of every stack.
function shown(node, ok = true) {
  if (!node) return undefined;
  if (node.hidden) ok = false;
  if (node.content?.mod === "agent-tasks") return ok;
  const kids = node.children ?? [];
  for (let i = 0; i < kids.length; i++) {
    const active = node.type !== "stack" || (node.active ? node.active === kids[i].id : i === 0);
    const found = shown(kids[i], ok && active);
    if (found !== undefined) return found;
  }
  return undefined;
}

const visible = () => (shown(layout()) ?? true) && window()?.visible !== false;
const same = (a, b) => a?.cwd === b?.cwd && a?.on === b?.on;

export function openTask(task, where) {
  openOverlay({ mod: "agent-tasks", kind: "dialog", modal: true, width: 960, height: 600, props: { modal: { task, where } } });
}

export class List {
  constructor(cx) {
    Object.assign(this, {
      at: null, reply: null, error: null, seen: {}, hideDone: localStorage.getItem("hide-done") === "1",
      loadedAt: 0, loading: null, again: false, run: 0, drag: null, rects: {}, goneAt: {}, watch: null, width: 360,
      askedAt: 0, shown: {}, working: "",
    });
    this.scroll = ScrollHandle.new();
    if (checking()) return;
    this.load(cx);
    // Follows the focused pane, and picks up changes that no watch reports.
    cx.timer.every(500, (cx) => {
      if (!visible() || this.drag) return;
      const place = here();
      if (place && (!same(place, this.at) || (!this.loading && Date.now() - this.loadedAt > POLL))) this.load(cx);
      // An agent that stops or goes on: the exact time replaces the one counted here. A bit
      // later, because an answered question is in Claude's file only after Herdr knows of it.
      const working = this.timed().map((t) => `${t.id}:${this.state(t).status}`).join();
      if (working !== this.working) {
        this.working = working;
        this.loadedAt = Date.now() - POLL + 1500;
      }
    });
    // Every redraw is one of the whole window, so only while there is a second to show.
    cx.timer.every(1000, (cx) => {
      if (visible() && !this.drag && this.timed().some((t) => ticking(t, this.state(t)))) cx.notify();
    });
    cx.spawn(async (cx) => {
      for (;;) {
        await nextChange();
        deliver(cx);
        this.load(cx);
      }
    });
  }

  close() {
    this.watch?.pending?.cancel();
    this.watch = null;
  }

  load(cx) {
    const place = here();
    if (!place) return;
    // One load of a place at a time: a slow machine would never get to answer otherwise.
    if (this.loading && same(place, this.loading)) {
      this.again = true;
      return;
    }
    const run = ++this.run;
    // The old list must not be used with another machine.
    if (this.at && this.at.on !== place.on) this.reply = this.error = null;
    this.at = this.loading = place;
    this.again = false;
    cx.spawn(async (cx) => {
      let reply = null, error = null;
      const seen = {}, askedAt = Date.now();
      try {
        reply = { ...await tasks(["list", "--all"], place), on: place.on };
        await Promise.all(reply.tasks.filter((t) => t.worker).map(async (t) => { seen[t.id] = await look(t.worker, place.on); }));
      } catch (e) {
        error = e;
      }
      if (run !== this.run) return; // another place was loaded meanwhile
      this.loading = null;
      this.loadedAt = Date.now();
      if (this.drag) return;
      if (this.again) return this.load(cx);
      const moved = reply?.path !== this.reply?.path;
      Object.assign(this, { reply, error, seen, askedAt });
      if (moved) this.scroll.scroll_to_item(0);
      this.follow(cx);
      this.forgetGone(cx);
      cx.notify();
    });
  }

  where() {
    return { cwd: this.reply.dir, on: this.reply.on };
  }

  state(task) {
    return stateOf(task, this.where(), this.seen[task.id]);
  }

  timed() {
    return this.reply ? this.reply.tasks.filter((t) => t.timed) : [];
  }

  // The time worked on a task, as text.
  time(task) {
    const spent = shownSpent(task, this.state(task), this.askedAt, Date.now());
    if (!task.timed) return duration(spent, false);
    const key = `${this.reply.dir} ${task.id} ${task.worker.timed_from}`;
    return duration(this.shown[key] = steady(this.shown[key], spent), true);
  }

  // Reloads as soon as the file changes. Only for this machine; others are polled.
  follow(cx) {
    const root = this.reply?.path && !this.reply.on ? `${this.reply.dir}/.claude` : null;
    if (this.watch?.root === root) return;
    this.watch?.pending?.cancel();
    const watch = this.watch = root ? { root } : null;
    if (!watch) return;
    cx.spawn(async (cx) => {
      try {
        while (this.watch === watch) {
          watch.pending = watchFolder(root);
          const paths = await watch.pending;
          if (this.watch === watch && paths.some((p) => p.endsWith("/tasks.yml") || p === root)) this.load(cx);
        }
      } catch {
        // No watch here (too many folders on Linux): the poll does it.
      }
    });
  }

  // A held task whose agent is gone has nobody left to tell. Not at first sight: Herdr
  // lists no agents for a moment when it starts or reconnects.
  forgetGone(cx) {
    const goneAt = {};
    for (const t of this.reply?.tasks ?? []) {
      if (t.status !== "hold" || !t.worker || this.state(t).kind !== "gone") continue;
      const key = tellKey(t, this.where());
      goneAt[key] = this.goneAt[key] ?? Date.now();
      if (Date.now() - goneAt[key] > 2 * POLL) this.change(["told", String(t.id)], cx);
    }
    this.goneAt = goneAt;
  }

  change(args, cx) {
    const where = this.where();
    cx.spawn(async (cx) => {
      try {
        await tasks(args, where);
      } catch (error) {
        notify({ title: "Couldn't change the task", body: error.message, level: "error" });
      }
      changed();
      cx.notify();
    });
  }

  tell(task, cx) {
    tellLater(task.status === "hold" ? "hold" : "edit", task, this.where());
    cx.notify();
  }

  // The rows that can be dragged: all but the done ones.
  rows() {
    return groups(this.reply?.tasks ?? []).active;
  }

  // Dragging. Positions and boxes are both in window pixels.
  dragged(e, cx) {
    const { drag } = this;
    if (!drag) return;
    if (e.pressed_button !== "left") return this.dropped(cx, false);
    // A press that slips a little is not a drag.
    if (!drag.target && Math.abs(e.position.y - drag.from) < 5) return;
    const rows = this.rows().filter((t) => this.rects[t.id]).map((t) => ({ id: t.id, top: this.rects[t.id].y, height: this.rects[t.id].height }));
    drag.target = dropTarget(rows, e.position.y);
    const box = this.rects.body, ids = this.rows().map((t) => t.id);
    if (box && Date.now() - (drag.scrolled ?? 0) > 120) {
      const inside = rows.filter((r) => r.top >= box.y - 1 && r.top + r.height <= box.y + box.height + 1);
      const next = e.position.y < box.y + 30 ? ids.indexOf(inside[0]?.id) - 1
        : e.position.y > box.y + box.height - 30 ? ids.indexOf(inside[inside.length - 1]?.id) + 1 : -1;
      if (next >= 0 && next < ids.length) { this.scroll.scroll_to_item(next); drag.scrolled = Date.now(); }
    }
    cx.notify();
  }

  dropped(cx, keep) {
    const { drag } = this;
    if (!drag) return;
    this.drag = null;
    this.rects = {};
    this.loadedAt = 0; // a load that ended during the drag was not shown
    const args = keep && drag.target && moveArgs(drag.id, drag.target, this.rows().map((t) => t.id));
    if (args) {
      // Shown at once; the reload after the change corrects it if that failed.
      const list = this.reply.tasks, [task] = list.splice(list.findIndex((t) => t.id === drag.id), 1);
      const next = drag.target.bottom ? list.findIndex((t) => t.id === Number(args[3])) + 1 : list.findIndex((t) => t.id === drag.target.before);
      list.splice(next, 0, task);
      this.run++; // a load under way has the old order
      this.loading = null;
      this.change(args, cx);
    }
    cx.notify();
  }

  agentLines(task, held, reminderOnly = false) {
    const t = theme(), state = this.state(task);
    if (state.kind === "none") return [];
    const gone = state.kind === "gone", canJump = Boolean(state.terminal);
    if (gone && held) return [];
    const line = h_flex().id(`agent-${task.id}`).h(26).px(8).gap(7).items_center().text_size(12).text_color(t.foreground)
      .on_mouse_down("left", stop)
      .child(dot(state))
      .child(h_flex().flex_1().min_w(0).gap(6)
        .child(div().min_w(0).truncate().child(gone ? "Agent gone" : state.label))
        .child(div().flex_none().text_color(t.muted).child(gone ? "" : agentWord(state))))
      .when(canJump, (el) => el.hover((s) => s.bg(t.selected)).tooltip("Go to agent")
        .on_click((_e, cx) => { cx.stop_propagation(); jump(state); }).child(icon("arrow-up-right", 14).text_color(t.muted)))
      .when(gone && state.canResume, (el) => el.hover((s) => s.bg(t.selected)).tooltip("Continue the session in a new tab")
        .on_click((_e, cx) => { cx.stop_propagation(); resume(task.worker); }).child("Resume").child(icon("rotate-ccw", 14).text_color(t.muted)));
    if (gone || !needsTelling(task)) return reminderOnly ? [] : [line];
    const busy = telling.has(tellKey(task, this.where())), off = state.kind !== "live" || busy;
    return [...(reminderOnly ? [] : [line]), h_flex().id(`tell-row-${task.id}`).h(30).pl(8).pr(4).gap(7).items_center().text_size(12).text_color(t.muted)
      .when(!reminderOnly, (el) => el.border_t(1).border_color(t.border)).on_mouse_down("left", stop).on_click(stop)
      .child(div().flex_1().min_w(0).truncate().child(held ? "Agent doesn't know it's on hold" : "Agent hasn't seen the latest edit"))
      .child(button(`tell-${task.id}`, busy ? "Telling…" : "Tell",
        (_e, cx) => { cx.stop_propagation(); this.tell(task, cx); }, { disabled: off, height: 22 }))];
  }

  // Writes a request into the focused agent's prompt, for the person to send. Not for held
  // and done tasks, nor for the agent that has the task already; those keep the space, so
  // the numbers stay in line.
  handOver(task, target) {
    const t = theme(), lane = h_flex().id(`hand-over-${task.id}`).size(20).flex_none().items_center().justify_center().rounded(5);
    const state = this.state(task);
    if (!["open", "in_progress"].includes(task.status) || state.terminal === target.address) return lane;
    return lane.text_color(t.dim).hover((s) => s.bg(t.selected).text_color(t.foreground))
      .tooltip("Write to the focused agent, without sending").on_mouse_down("left", stop)
      .on_click((_e, cx) => { cx.stop_propagation(); cx.spawn(() => prefill(task, target.address)); })
      .child(icon("play", 13));
  }

  // What the focused agent is working on, above the list and always in view. The same
  // tasks stay in the list, where they can be dragged.
  current() {
    const t = theme(), found = currentTasks(this.reply?.tasks ?? [], (task) => this.state(task), focusedAgent()?.address);
    if (!found.length) return null;
    return v_flex().id("tasks-current").flex_none().bg(t.chrome).border_b(1).border_color(t.border)
      // A scroll area takes all the height it may have, so only when it is needed.
      .when(found.length > 2, (el) => el.h(260).overflow_y_scrollbar())
      .child(div().flex_none().pl(14).pt(8).text_size(11).text_color(t.muted).child("Current"))
      .children(found.map((task) => this.row(task, false, true)));
  }

  // `current`: the copy above the list. It has no handle, and leaves out the agent, who is in focus.
  row(task, last, current = false) {
    const t = theme(), held = task.status === "hold", done = task.status === "done", drag = current ? null : this.drag;
    // Two lines of about 6 px characters, beside the 64 px of handle, icon and padding.
    const text = excerpt(task.description, Math.max(40, Math.floor((this.width - 64) / 6) * 2 - 8)), agent = task.worker ? this.agentLines(task, held, current) : [];
    const target = current ? null : focusedAgent(), time = this.time(task);
    const above = drag?.target?.before === task.id, below = Boolean(drag?.target?.bottom) && last;
    const mark = (el) => el.absolute().left(8).right(8).h(2).rounded(1).bg(t.accent);
    return h_flex().id(`task-${task.id}`).relative().flex_none().w_full().items_start().pl(6).pr(12).py(10).gap(6)
      .when(!current, (el) => el.border_b(1).border_color(t.border))
      .when(!drag, (el) => el.hover((s) => s.bg(t.hover)))
      .when(Boolean(drag), (el) => el.on_window_mouse_move((e) => { this.rects[task.id] = e.bounds; }))
      .on_click(() => openTask(task, this.where()))
      .on_mouse_down("right", (_e, cx) => { cx.stop_propagation(); openMenu(task, this.where(), true); })
      .child(current || done ? div().w(14).flex_none() : h_flex().id(`grip-${task.id}`).w(14).h(20).flex_none().items_center().justify_center().text_color(t.dim).cursor_grab()
        .hover((s) => s.text_color(t.foreground)).on_click(stop)
        .on_mouse_down("left", (e, cx) => { cx.stop_propagation(); this.drag = { id: task.id, target: null, from: e.position.y }; this.rects = {}; cx.notify(); })
        .child(icon("grip-vertical", 14)))
      .child(h_flex().id(`status-${task.id}`).size(20).flex_none().items_center().justify_center().rounded(5)
        .hover((s) => s.bg(t.selected)).tooltip("Set status").on_mouse_down("left", stop)
        .on_click((_e, cx) => { cx.stop_propagation(); openMenu(task, this.where(), false); }).child(statusIcon(task.status)))
      .child(v_flex().flex_1().min_w(0).when(drag?.id === task.id, (el) => el.opacity(0.4))
        .child(h_flex().gap(8).items_center()
          .child(div().flex_1().min_w(0).truncate().font_medium().text_color(held || done ? t.dim : t.foreground)
            .when(done, (el) => el.line_through()).child(task.title))
          .when(Boolean(time), (el) => el.child(div().flex_none().text_size(11).font_family(settings().font_family ?? "JetBrains Mono").text_color(t.dim).child(time)))
          .child(div().flex_none().text_size(12).text_color(t.dim).child(`#${task.id}`))
          .when(Boolean(target), (el) => el.child(this.handOver(task, target))))
        .when(Boolean(text), (el) => el.child(div().mt(2).text_size(12).text_color(held || done ? t.dim : t.muted).line_height("17px").max_h(34).overflow_hidden().child(text)))
        .when(agent.length > 0, (el) => el.child(v_flex().mt(7).rounded(6).overflow_hidden().bg(t.raised).children(agent))))
      .when(above, (el) => el.child(mark(div()).top(-1)))
      .when(below, (el) => el.child(mark(div()).bottom(-1)));
  }

  notice(title, detail, action = null) {
    const t = theme();
    return v_flex().flex_1().min_h(0).items_center().justify_center().p(24).gap(6)
      .child(icon("list-todo", 24).text_color(t.dim))
      .child(div().text_color(t.foreground).child(title))
      .child(div().w_full().text_size(12).text_center().text_color(t.muted).child(detail))
      .when(Boolean(action), (el) => el.child(div().mt(8).child(action)));
  }

  body() {
    const { reply, error, at } = this, rows = this.rows();
    if (error?.code === 127)
      return this.notice("herdr-tasks is not installed", `Link bin/herdr-tasks into a folder on the PATH${at.on ? ` on ${at.on}` : ""}, for example ~/.local/bin.`);
    if (error) return this.notice("Couldn't read the tasks", `${error.message}${error.line ? ` (tasks.yml, line ${error.line})` : ""}`);
    if (!reply) return this.notice("Loading tasks…", "");
    const add = button("add-first", "Add task…", () => openTask(null, this.where()), { before: icon("plus", 14) });
    const t = theme(), done = this.hideDone ? [] : groups(reply.tasks).done;
    if (!rows.length && !done.length && reply.tasks.length) return this.notice("All tasks are done", "Show them with the filter button above.", add);
    if (!rows.length && !done.length) return this.notice("No tasks yet", reply.path ?? `They will be kept in ${reply.dir}/.claude/tasks.yml`, add);
    return v_flex().id("tasks-scroll").flex_1().min_h(0).overflow_y_scrollbar().track_scroll(this.scroll)
      .when(Boolean(this.drag), (el) => el.on_window_mouse_move((e) => { this.rects.body = e.bounds; }))
      .children(rows.map((task, i) => this.row(task, i === rows.length - 1)))
      .when(rows.length > 0 && done.length > 0, (el) => el.child(div().h(24).flex_none().border_b(1).border_color(t.border)))
      .children(done.map((task) => this.row(task, false)));
  }

  render() {
    const t = theme(), open = (this.reply?.tasks ?? []).filter((x) => x.status !== "done").length, current = this.current();
    return v_flex().id("tasks").size_full().min_h(0).overflow_hidden().bg(t.surface).text_size(13).text_color(t.foreground)
      .on_size_change((size, cx) => { this.width = size.width; cx.notify(); })
      .when(Boolean(this.drag), (el) => el.cursor_grabbing()
        .on_window_mouse_move((e, cx) => this.dragged(e, cx))
        .on_window_mouse_up("left", (_e, cx) => this.dropped(cx, true)))
      .child(h_flex().h(42).flex_none().pl(14).pr(8).gap(8).items_center().bg(t.chrome).border_b(1).border_color(t.border)
        .child(icon("list-todo"))
        .child(div().font_semibold().child("Tasks"))
        .child(div().flex_1().text_size(12).text_color(t.dim).child(this.reply ? String(open) : ""))
        .child(iconButton("show-done", "funnel", this.hideDone ? "Show done tasks" : "Hide done tasks", (_e, cx) => {
          this.hideDone = !this.hideDone;
          localStorage.setItem("hide-done", this.hideDone ? "1" : "0");
          cx.notify();
        }, this.hideDone))
        .when(Boolean(this.reply), (el) => el.child(iconButton("add", "plus", "Add task", () => openTask(null, this.where())))))
      .when(Boolean(current), (el) => el.child(current))
      .child(this.body());
  }
}
