// One task: title, status, agent, markdown on the left and rendered on the right.

import { div } from "gpui-kit";
import { v_flex, h_flex, Editor, EditorState, Input, InputState, Popover, TextView } from "gpui-base";
import { closeOverlay, settings, theme } from "herdr";
import { carryOut, jump, look, nextChange, resume, stateOf, tasks, tellKey, tellLater, telling } from "./api.js";
import { changeArgs } from "./ask.js";
import { duration, needsTelling, question, shownSpent, steady } from "./logic.js";
import { statusArgs } from "./menu.js";
import { STATUS, agentWord, button, dot, icon, iconButton, questionRow, statusIcon } from "./ui.js";

const NARROW = 760;

export class Modal {
  constructor({ task, where }, overlay, cx) {
    Object.assign(this, {
      task, where, overlay, seen: {}, width: 960, preview: false,
      ask: null, busy: null, picking: false, error: null, closed: false,
      askedAt: Date.now(), typing: false, ownTime: "",
    });
    const t = theme();
    this.handle = cx.focus_handle();
    this.title = InputState.new({ placeholder: "Title", value: task?.title ?? "" });
    this.text = EditorState.new({
      language: "markdown", value: task?.description ?? "", soft_wrap: true, font_family: settings().font_family,
      syntax: { heading: t.ansi4, strong: t.foreground, emphasis: t.foreground, code: t.ansi2, quote: t.dim, list: t.ansi5, link: t.accent },
    });
    this.title.on("change", (_e, cx) => { this.error = null; cx.notify(); });
    this.text.on("change", (_e, cx) => cx.notify());
    this.title.on("submit", (_e, cx) => this.save(cx));
    if (task) {
      this.time = InputState.new({ placeholder: "No time", value: "" });
      this.time.on("change", (_e, cx) => { if (this.timeChanged()) this.error = null; cx.notify(); });
      this.time.on("submit", (_e, cx) => this.save(cx));
      this.time.on("focus", () => { this.typing = true; });
      this.time.on("blur", () => { this.typing = false; });
      this.showTime();
      cx.timer.every(1000, () => this.showTime());
    }
    // Herdr closes a dialog on Esc before on_key_down gets it. A binding of our own comes first.
    cx.bind_keys([{ keystroke: "escape", action: "agent_tasks_escape", context: "AgentTasksModal" }]);
    const first = task ? this.handle : this.title;
    first.focus();
    // As in Herdr's own dialogs: the first focus can come before the dialog is shown.
    if (!task) cx.timer.after(400, () => { if (!this.closed && !this.dirty()) first.focus(); });
    cx.spawn((cx) => this.refresh(cx));
    // Status and agent follow changes made elsewhere; the text being edited is left alone.
    cx.spawn(async (cx) => {
      while (!this.closed) {
        await nextChange();
        await this.refresh(cx);
      }
    });
    cx.timer.every(5000, (cx) => { if (!this.busy) cx.spawn((cx) => this.refresh(cx)); });
  }

  close() {
    this.closed = true;
    this.title.release();
    this.text.release();
    this.time?.release();
  }

  async refresh(cx) {
    if (!this.task) return;
    try {
      const askedAt = Date.now();
      const { task } = await tasks(["show", String(this.task.id)], this.where);
      const seen = await look(task.worker, this.where.on);
      if (this.closed) return;
      // The saved title and text stay as they were opened, so a save still notices the change.
      this.task = { ...this.task, status: task.status, worker: task.worker, current: task.rev, spent: task.spent, timed: task.timed };
      this.seen = seen;
      this.askedAt = askedAt;
      this.showTime();
      cx.notify();
    } catch {
      // Deleted or unreadable: saving says so.
    }
  }

  // The task as the agent sees it, for the reminder.
  current() {
    return { ...this.task, rev: this.task.current ?? this.task.rev };
  }

  state() {
    return stateOf(this.task, this.where, this.seen);
  }

  body() {
    const text = this.text.value().replace(/\n+$/, "");
    return text.trim() ? `${text}\n` : "";
  }

  // Keeps the time field up to date, until the user is in it or has changed it.
  showTime() {
    if (this.closed || this.typing || this.timeChanged()) return;
    this.shown = steady(this.shown, shownSpent(this.task, this.state(), this.askedAt, Date.now()));
    const text = duration(this.shown, true);
    if (text === this.ownTime) return;
    this.ownTime = text;
    this.time.set_value(text);
  }

  timeChanged() {
    return Boolean(this.time) && this.time.value().trim() !== this.ownTime;
  }

  timeArg() {
    return `--time=${this.time.value().trim() || "0"}`;
  }

  textChanged() {
    return this.title.value() !== (this.task?.title ?? "") || this.body() !== (this.task?.description ?? "");
  }

  dirty() {
    return this.textChanged() || this.timeChanged();
  }

  leave() {
    closeOverlay(this.overlay);
  }

  cancel(cx) {
    if (this.busy) return;
    if (this.ask) this.ask = null;
    else if (this.picking) this.picking = false;
    else if (this.dirty()) this.ask = { kind: "discard" };
    else return this.leave();
    cx.notify();
  }

  goTo(state) {
    this.leave();
    jump(state);
  }

  editArgs(overwrite) {
    const args = ["edit", ...(overwrite || !this.task.rev ? [] : [`--expect=${this.task.rev}`])];
    if (this.title.value() !== this.task.title || overwrite) args.push(`--title=${this.title.value()}`);
    if (this.body() !== this.task.description || overwrite) args.push(`--description=${this.body()}`);
    if (this.timeChanged()) args.push(this.timeArg());
    return [...args, String(this.task.id)];
  }

  save(cx) {
    if (this.busy || this.ask || !this.title.value().trim()) return;
    if (this.task && !this.dirty()) return this.leave();
    if (!this.task) return this.perform("only", "add", () => ["add", `--description=${this.body()}`, "--", this.title.value()], cx);
    // The time is nothing the agent has to know about.
    if (!this.textChanged()) return this.perform("only", "edit", () => ["edit", this.timeArg(), String(this.task.id)], cx);
    this.request("edit", () => this.editArgs(false), cx);
  }

  // Asks about the agent first when there is one to ask about. `args` is called when the
  // answer is given: the text can still be edited while the question shows.
  request(kind, args, cx, looked = false) {
    if (this.state().kind === "checking" && !looked)
      return void cx.spawn(async (cx) => {
        await this.refresh(cx);
        if (!this.closed && !this.busy && !this.ask) this.request(kind, args, cx, true);
      });
    if (question(kind, this.state(), this.task)) this.ask = { kind, args };
    else this.perform("only", kind, args, cx);
    cx.notify();
  }

  perform(choice, kind, args, cx) {
    const sent = { title: this.title.value(), body: this.body(), time: this.time?.value() };
    const command = args();
    this.busy = choice;
    this.error = null;
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        const { task } = await carryOut(choice, kind, command, this.task ?? {}, this.where);
        if (this.closed) return;
        if (kind === "status" || kind === "hold") await this.refresh(cx);
        else if (kind === "delete" || (this.title.value() === sent.title && this.body() === sent.body && (this.time?.value() === sent.time || !this.timeChanged()))) return this.leave();
        else { // typed on while it was being saved: that is not saved yet
          this.task = task;
          if (this.time) this.ownTime = sent.time.trim();
        }
        this.ask = null;
      } catch (error) {
        if (error.code === 3) this.ask = { kind: "conflict" };
        else {
          this.ask = null;
          this.error = error.message ?? String(error);
        }
      } finally {
        this.busy = null;
      }
      cx.notify();
    });
  }

  choose(id, cx) {
    const { kind, args } = this.ask;
    if (id === "back") this.ask = null;
    else if (id === "discard") return this.leave();
    else if (id === "overwrite") {
      this.ask = null;
      return this.request("edit", () => this.editArgs(true), cx);
    } else if (id === "reload") {
      cx.spawn(async (cx) => {
        try {
          const { task } = await tasks(["show", String(this.task.id)], this.where);
          this.task = task;
          this.title.set_value(task.title);
          this.text.set_value(task.description);
          this.time.set_value(this.ownTime);
          this.askedAt = Date.now();
          this.ask = null;
        } catch (error) {
          this.error = error.message;
          this.ask = null;
        }
        cx.notify();
      });
    } else return this.perform(id, kind, args, cx);
    cx.notify();
  }

  setStatus(status, cx) {
    this.picking = false;
    if (status === this.task.status) return cx.notify();
    if (status === "hold") return this.request("hold", () => changeArgs("hold", this.task.id), cx);
    const held = this.task.status === "hold" && status === "in_progress";
    if (!held) return this.perform("only", "status", () => statusArgs(this.task.id, status), cx);
    // Choosing In progress on a held task is the user releasing it.
    cx.spawn(async (cx) => {
      try {
        await tasks(statusArgs(this.task.id, "open"), this.where);
        this.perform("only", "status", () => statusArgs(this.task.id, status), cx);
      } catch (error) {
        this.error = error.message;
        cx.notify();
      }
    });
  }

  agentButton() {
    const state = this.state();
    if (state.terminal)
      return button("go", state.label, (_e, cx) => {
        if (this.dirty()) { this.ask = { kind: "discard", then: state }; cx.notify(); } else this.goTo(state);
      }, { before: dot(state), after: icon("arrow-up-right", 14) }).tooltip(`Go to agent${agentWord(state) ? ` · ${agentWord(state)}` : ""}`);
    if (state.kind === "gone" && state.canResume && this.task.status === "in_progress")
      return button("resume", "Resume", () => { const { worker } = this.task; this.leave(); resume(worker); },
        { before: dot(state), after: icon("rotate-ccw", 14) }).tooltip("Agent gone. Continue its session in a new tab");
    return null;
  }

  footer() {
    const t = theme(), { ask, busy, task } = this;
    const bar = (el) => el.id("task-footer").h(53).flex_none().px(18).gap(8).items_center().border_t(1).border_color(t.border);
    if (ask) {
      const state = this.state();
      const q = ask.kind === "discard" ? { text: "You have unsaved changes.", buttons: [{ id: "back", label: "Keep editing" }, { id: "discard", label: "Discard changes", primary: true }] }
        : ask.kind === "conflict" ? { text: "This task was changed while you were editing it.", buttons: [{ id: "back", label: "Back" }, { id: "reload", label: "Load the new version" }, { id: "overwrite", label: "Overwrite", primary: true }] }
        : question(ask.kind, state, task) ?? { text: "The agent is not running any more.", buttons: [{ id: "back", label: "Back" }, { id: "only", label: ask.kind === "hold" ? "Hold" : "Save", primary: true }] };
      const choose = (id, cx) => {
        if (id === "discard" && ask.then) return this.goTo(ask.then);
        this.choose(id, cx);
      };
      return bar(h_flex()).bg(t.raised).children(questionRow(q, ask.kind === "discard" || ask.kind === "conflict" ? { kind: "none" } : state, busy, choose));
    }
    const agent = task && this.state(), remind = task && agent.kind !== "gone" && needsTelling(this.current());
    const underway = Boolean(task) && telling.has(tellKey(task, this.where));
    return bar(h_flex())
      .when(Boolean(task), (el) => el.child(button("delete", "Delete…", (_e, cx) => this.request("delete", () => changeArgs("delete", task.id), cx), { kind: "quiet", disabled: Boolean(busy) }).text_color(t.ansi1).ml(-11)))
      .child(div().flex_1().min_w(0).truncate().text_size(12).text_color(this.error ? t.ansi1 : t.muted)
        .child(this.error ?? (remind ? (task.status === "hold" ? "Agent doesn't know it's on hold" : "Agent hasn't seen the latest edit") : "")))
      .when(Boolean(remind) && !this.error, (el) => el.child(button("tell-now", underway ? "Telling…" : "Tell",
        (_e, cx) => { tellLater(task.status === "hold" ? "hold" : "edit", task, this.where); cx.notify(); }, { disabled: agent.kind !== "live" || underway })))
      .child(button("cancel", "Cancel", (_e, cx) => this.cancel(cx)))
      .child(button("save", busy ? "Saving…" : task ? "Save" : "Add", (_e, cx) => this.save(cx),
        { kind: "primary", disabled: Boolean(busy) || !this.title.value().trim(), after: div().text_size(11).opacity(0.65).child("⌘S") }));
  }

  statusPicker() {
    const t = theme(), { task } = this;
    return Popover.new("status").open(this.picking).on_open_change((open, cx) => { this.picking = open && !this.busy; cx.notify(); })
      .trigger(button("status-now", STATUS[task.status].label, null, { before: statusIcon(task.status, 15), after: icon("chevron-down", 14) }))
      .content(v_flex().id("status-menu").mt(4).w(160).p(5).rounded(9).border_1().border_color(t.border).bg(t.popover).shadow_lg()
        .children(Object.keys(STATUS).map((s) => h_flex().id(`pick-${s}`).h(30).px(8).gap(9).items_center().rounded(7)
          .when(s === task.status, (x) => x.bg(t.selected)).hover((x) => x.bg(t.hover))
          .on_click((_e, cx) => this.setStatus(s, cx)).child(statusIcon(s)).child(STATUS[s].label))));
  }

  render() {
    const t = theme(), { task } = this, narrow = this.width < NARROW, text = this.text.value();
    const editor = () => v_flex().flex_1().min_w(0).min_h(0).pt(12).bg(t.background)
      .child(Editor.new(this.text).font_family(settings().font_family ?? "JetBrains Mono").text_size(12.5).flex_1().min_h(0));
    const rendered = () => div().id("task-preview").flex_1().min_w(0).min_h(0).h_full().overflow_y_scrollbar().px(18).py(14).text_size(13.5)
      .child(text.trim() ? TextView.markdown("task-markdown", text).raw_html(false).selectable(true) : div().text_color(t.dim).child("Nothing to preview"));
    const time = (height) => h_flex().id("time").flex_none().w(104).tooltip("Time worked, for example 1h 20m")
      .child(Input.new(this.time).w_full().h(height).px(8).rounded(7).border_1().border_color(t.border).bg(t.background).text_size(12.5).text_color(t.foreground));
    const agent = task && this.agentButton();
    return v_flex().id("task-modal").track_focus(this.handle).size_full().min_h(0).bg(t.surface).text_size(13).text_color(t.foreground)
      .on_size_change((size, cx) => { if (size.width < NARROW !== this.width < NARROW) cx.notify(); this.width = size.width; })
      .key_context("AgentTasksModal").on_action("agent_tasks_escape", (_e, cx) => this.cancel(cx))
      .on_key_down((e, cx) => {
        if (e.keystroke !== "cmd-s" && e.keystroke !== "ctrl-s") return;
        if (!e.is_held) this.save(cx);
        cx.stop_propagation();
      })
      .child(h_flex().h(53).flex_none().pl(18).pr(12).gap(10).items_center().border_b(1).border_color(t.border)
        .child(div().flex_none().text_color(t.dim).child(task ? `#${task.id}` : "New"))
        .child(Input.new(this.title).flex_1().min_w(0).h(32).px(8).rounded(7).border_1().border_color(t.border).bg(t.background).text_size(14).text_color(t.foreground))
        .when(Boolean(task), (el) => el.child(this.statusPicker()))
        .when(Boolean(task) && !narrow, (el) => el.child(time(28)))
        .when(Boolean(agent), (el) => el.child(agent))
        .child(iconButton("close", "x", "Close", (_e, cx) => this.cancel(cx))))
      .when(narrow, (el) => el.child(h_flex().h(38).flex_none().px(18).gap(6).items_center()
        .child(button("write", "Write", (_e, cx) => { this.preview = false; cx.notify(); }, { kind: this.preview ? "quiet" : "plain", height: 26 }))
        .child(button("preview", "Preview", (_e, cx) => { this.preview = true; cx.notify(); }, { kind: this.preview ? "plain" : "quiet", height: 26 }))
        .child(div().flex_1()).when(Boolean(task), (row) => row.child(time(26)))))
      .child(h_flex().flex_1().min_h(0).items_stretch()
        .when(!narrow || !this.preview, (el) => el.child(editor()))
        .when(!narrow, (el) => el.child(div().w(1).flex_none().bg(t.border)))
        .when(!narrow || this.preview, (el) => el.child(rendered())))
      .child(this.footer());
  }
}
