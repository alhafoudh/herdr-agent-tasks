// Pieces shared by the list and its overlays.

import { div, svg } from "gpui-kit";
import { h_flex } from "gpui-base";
import { theme } from "herdr";

export const icon = (name, size = 16) => svg(`mods/agent-tasks/${name}.svg`).size(size).flex_none();

export const STATUS = {
  open: { label: "Open", icon: "circle" },
  in_progress: { label: "In progress", icon: "clock" },
  hold: { label: "Hold", icon: "circle-pause" },
  done: { label: "Done", icon: "circle-check" },
};

// Yellow, blue, purple and green of the theme. Each status has its own shape as well.
export function statusIcon(status, size) {
  const t = theme();
  return icon(STATUS[status].icon, size).text_color({ open: t.ansi3, in_progress: t.ansi4, hold: t.ansi5, done: t.ansi2 }[status]);
}

const AGENT = { working: "Working", blocked: "Needs you", done: "Done", idle: "Idle" };
export const agentWord = (state) => AGENT[state.status] ?? "";

export function dot(state) {
  const t = theme(), color = { working: t.working, blocked: t.blocked, done: t.done, idle: t.idle }[state.status];
  return color ? div().size(7).flex_none().rounded(4).bg(color) : div().size(7).flex_none().rounded(4).border_1().border_color(t.dim);
}

export const stop = (_e, cx) => cx.stop_propagation();

// kind: "plain", "primary", "danger" or "quiet"
export function button(id, label, onClick, { kind = "plain", disabled = false, before = null, after = null, height = 28 } = {}) {
  const t = theme();
  const [bg, fg, border] = {
    plain: [t.raised, t.foreground, t.border], primary: [t.solid, t.solid_foreground, t.solid],
    danger: [t.ansi1, t.background, t.ansi1], quiet: ["#00000000", t.muted, "#00000000"],
  }[kind];
  return h_flex().id(id).h(height).px(height < 28 ? 9 : 11).gap(7).flex_none().items_center().justify_center().rounded(7)
    .border_1().border_color(border).bg(bg).text_color(fg).text_size(12.5).whitespace_nowrap()
    .when(kind === "primary" || kind === "danger", (el) => el.font_medium())
    .when(disabled, (el) => el.opacity(0.45))
    .when(!disabled, (el) => (kind === "primary" || kind === "danger" ? el.hover((s) => s.opacity(0.88)) : el.hover((s) => s.bg(t.hover).text_color(t.foreground))))
    .when(!disabled && Boolean(onClick), (el) => el.on_click(onClick))
    // Without onClick it is only the face of a popover, which needs the press itself.
    .when(Boolean(onClick), (el) => el.on_mouse_down("left", stop))
    .when(Boolean(before), (el) => el.child(before))
    .child(label)
    .when(Boolean(after), (el) => el.child(after));
}

export function iconButton(id, name, label, onClick, on = false) {
  const t = theme();
  return h_flex().id(id).size(26).flex_none().items_center().justify_center().rounded(6).text_color(on ? t.foreground : t.muted)
    .when(on, (el) => el.bg(t.selected)).hover((s) => s.bg(t.hover).text_color(t.foreground))
    .on_mouse_down("left", stop).on_click(onClick).tooltip(label).child(icon(name));
}

// A question from logic.js as a row: its text, then its buttons.
export function questionRow(q, state, busy, choose) {
  const t = theme();
  return [
    h_flex().flex_1().min_w(0).gap(8).items_center()
      .when(state.kind === "live" || state.kind === "blocked", (el) => el.child(dot(state)))
      .child(div().flex_1().min_w(0).text_color(t.foreground).child(q.text)),
    ...q.buttons.map((b) => button(`ask-${b.id}`, busy === b.id ? "Working…" : b.label, (_e, cx) => choose(b.id, cx),
      { kind: b.primary ? (b.label === "Delete" ? "danger" : "primary") : "plain", disabled: Boolean(busy) })),
  ];
}
