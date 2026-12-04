// Các ô sửa thông tin nhà thờ, điền sẵn dữ liệu hiện tại. Dùng chung cho trang đề nghị công khai và
// "Sửa rồi duyệt" của admin. Giá trị có dạng giống API /api/de-nghi/hien-tai: masses {"0": ["5:00"], ...}
// (0 = Thứ Hai ... 6 = Chúa Nhật), các trường chữ là chuỗi (rỗng = chưa có).
import { esc } from "./format.js";
import { reducedMotion } from "./fx.js";

export const DAY_NAMES = { 0: "Thứ Hai", 1: "Thứ Ba", 2: "Thứ Tư", 3: "Thứ Năm", 4: "Thứ Sáu", 5: "Thứ Bảy", 6: "Chúa Nhật" };
const DAY_ORDER = ["6", "0", "1", "2", "3", "4", "5"];  // Chúa Nhật đầu tiên như bảng giờ lễ quen thuộc
const COPY_TARGETS = ["1", "2", "3", "4", "5"];
const MAX_PER_DAY = 15;
const MINUTES = Array.from({ length: 12 }, (_, i) => String(i * 5).padStart(2, "0"));

export const FIELD_LABELS = {
  masses: "Giờ Thánh lễ", mass_note: "Ghi chú giờ lễ", confession: "Giờ giải tội", adoration: "Chầu Thánh Thể",
  patron: "Bổn mạng", founded: "Năm thành lập", phone: "Điện thoại nhà thờ", email: "Email nhà thờ",
  website: "Website", history: "Lược sử",
};

const FIELDS = {
  mass_note: { kind: "textarea", max: 500, rows: 3, hint: "Ví dụ: Lễ thiếu nhi 8:00 Chúa Nhật; tháng 12 có thêm lễ đêm." },
  confession: { kind: "textarea", max: 300, rows: 2, hint: "Ví dụ: Thứ Bảy 16:00–17:00; trước mỗi thánh lễ." },
  adoration: { kind: "textarea", max: 300, rows: 2, hint: "Ví dụ: Thứ Năm đầu tháng, 19:00." },
  patron: { kind: "text", max: 100 },
  founded: { kind: "text", max: 100 },
  phone: { kind: "tel", max: 50 },
  email: { kind: "email", max: 200 },
  website: { kind: "url", max: 300, hint: "Bắt đầu bằng https://" },
  history: { kind: "textarea", max: 5000, rows: 8 },
};
const TEXT_FIELDS = Object.keys(FIELDS);

const INPUT_ATTRS = {
  text: 'type="text" autocomplete="off"',
  tel: 'type="tel" inputmode="tel" autocomplete="off"',
  email: 'type="email" inputmode="email" autocomplete="off" autocapitalize="off" spellcheck="false"',
  url: 'type="url" inputmode="url" autocomplete="off" autocapitalize="off" spellcheck="false"',
};

export const SECTIONS = [
  { id: "gio-le", title: "Giờ Thánh lễ", fields: ["masses", "mass_note"] },
  { id: "giai-toi", title: "Giờ giải tội và chầu", fields: ["confession", "adoration"] },
  { id: "luoc-su", title: "Lược sử và liên lạc", fields: ["patron", "founded", "phone", "email", "website", "history"] },
];

const toMinutes = (t) => { const [h, m] = t.split(":"); return Number(h) * 60 + Number(m); };
const norm = (v) => (v ?? "").replace(/\r\n/g, "\n").trim();

// ---------- HTML ----------

function options(values, selected, placeholder) {
  const head = placeholder ? `<option value="">${placeholder}</option>` : "";
  return head + values.map((v) => `<option value="${v}"${v === selected ? " selected" : ""}>${v}</option>`).join("");
}

function rowHtml({ time, orig, removed }) {
  const [h, m] = time ? time.split(":") : ["", "00"];
  const minutes = MINUTES.includes(m) ? MINUTES : [...MINUTES, m].sort();
  const hours = Array.from({ length: 24 }, (_, i) => String(i));
  const off = removed ? " disabled" : "";
  const action = removed
    ? `<button type="button" class="btn-row" data-act="remove">Hoàn lại</button>`
    : `<button type="button" class="row-x" data-act="remove" aria-label="Xoá giờ lễ này"><span aria-hidden="true">×</span></button>`;
  return `
    <li class="time-row${removed ? " is-removed" : ""}" data-orig="${esc(orig)}">
      <button type="button" class="drag-handle" aria-label="Kéo lên xuống để đổi thứ tự"${off}>
        <span aria-hidden="true">⋮⋮</span></button>
      <span class="mass-no" aria-hidden="true"></span>
      <span class="time-pick">
        <select class="sel-h" aria-label="Giờ" required${off}>${options(hours, h, time ? "" : "Giờ")}</select>
        <span class="colon" aria-hidden="true">:</span>
        <select class="sel-m" aria-label="Phút"${off}>${options(minutes, m)}</select>
      </span>
      ${action}
    </li>`;
}

// Giờ đang chọn + giờ hiện tại bị bỏ (hiện mờ, có nút "Hoàn lại"), sắp theo giờ.
function rowsFor(times, origTimes) {
  const kept = times.map((t) => ({ time: t, orig: origTimes.includes(t) ? t : "", removed: false }));
  const removed = origTimes.filter((t) => !times.includes(t)).map((t) => ({ time: t, orig: t, removed: true }));
  return [...kept, ...removed].sort((a, b) => toMinutes(a.time) - toMinutes(b.time));
}

function dayHtml(day, times, origTimes) {
  const copy = day === "0"
    ? `<button type="button" class="btn-line" data-act="copy-monday">Chép giờ Thứ Hai sang Thứ Ba – Thứ Bảy</button>` : "";
  return `
    <fieldset class="day" data-day="${day}">
      <legend>${DAY_NAMES[day]} <span class="changed-tag">đã thay đổi</span></legend>
      <ul class="times">${rowsFor(times, origTimes).map(rowHtml).join("")}</ul>
      <p class="empty-day">Không có lễ</p>
      <button type="button" class="btn-line" data-act="add">+ Thêm giờ lễ</button>
      <p class="field-error" data-err="day-${day}" role="alert"></p>
      ${copy}
    </fieldset>`;
}

function textFieldHtml(name, value) {
  const f = FIELDS[name];
  const id = `f-${name}`;
  const attrs = `id="${id}" name="${name}" maxlength="${f.max}" aria-describedby="${f.hint ? `${id}-hint ` : ""}${id}-err"`;
  const control = f.kind === "textarea"
    ? `<textarea ${attrs} rows="${f.rows}">${esc(value)}</textarea>`
    : `<input ${attrs} ${INPUT_ATTRS[f.kind]} value="${esc(value)}">`;
  return `
    <div class="field" data-field="${name}">
      <label for="${id}">${FIELD_LABELS[name]} <span class="changed-tag">đã thay đổi</span></label>
      ${f.hint ? `<p class="hint" id="${id}-hint">${f.hint}</p>` : ""}
      ${control}
      <p class="field-error" id="${id}-err" data-err="${name}" role="alert"></p>
    </div>`;
}

function sectionHtml(section, current, start, isOpen) {
  const body = section.fields.map((name) => name === "masses"
    ? `<p class="field-error" data-err="masses" role="alert"></p>
       ${DAY_ORDER.map((d) => dayHtml(d, start.masses[d], current.masses[d])).join("")}`
    : textFieldHtml(name, start[name])).join("");
  return `
    <details class="form-section" data-section="${section.id}"${isOpen ? " open" : ""}>
      <summary><span class="summary-title">${section.title}</span><span class="summary-hint">(bấm mở)</span></summary>
      <div class="section-body">${body}</div>
    </details>`;
}

// ---------- Đọc giá trị ----------

function rowTime(row) {
  const h = row.querySelector(".sel-h").value;
  return h === "" ? "" : `${Number(h)}:${row.querySelector(".sel-m").value}`;
}

function activeRows(fieldset) {
  return [...fieldset.querySelectorAll(".time-row:not(.is-removed)")];
}

function readDay(fieldset) {
  const times = activeRows(fieldset).map(rowTime);
  const chosen = times.filter(Boolean);
  let error = "";
  if (times.length > chosen.length) error = "Chọn giờ cho giờ lễ mới, hoặc chạm vào giờ đó rồi bấm dấu X đỏ để xoá.";
  else if (new Set(chosen).size < chosen.length) error = "Có giờ lễ bị trùng.";
  else if (chosen.length > MAX_PER_DAY) error = "Quá nhiều giờ lễ trong một ngày.";
  return { times: chosen.sort((a, b) => toMinutes(a) - toMinutes(b)), error };
}

const sameTimes = (a, b) => a.length === b.length && a.every((t, i) => t === b[i]);

// values: toàn bộ giá trị trên form; changes: chỉ trường khác hiện tại; errors: {tên ô lỗi: thông báo}.
export function readUpdateForm(root, current) {
  const values = { masses: {} };
  const errors = {};
  for (const fs of root.querySelectorAll(".day")) {
    const { times, error } = readDay(fs);
    values.masses[fs.dataset.day] = times;
    if (error) errors[`day-${fs.dataset.day}`] = error;
  }
  for (const name of TEXT_FIELDS) values[name] = norm(root.querySelector(`[name="${name}"]`).value);
  const changes = {};
  if (Object.keys(values.masses).some((d) => !sameTimes(values.masses[d], current.masses[d]))) changes.masses = values.masses;
  for (const name of TEXT_FIELDS) if (values[name] !== norm(current[name])) changes[name] = values[name];
  return { values, changes, errors };
}

// ---------- Đánh dấu ô đã sửa ----------

function refreshMarks(root, current) {
  for (const fs of root.querySelectorAll(".day")) {
    const { times, error } = readDay(fs);
    fs.classList.toggle("is-changed", !sameTimes(times, current.masses[fs.dataset.day]));
    fs.classList.toggle("is-empty", !fs.querySelector(".time-row"));
    fs.querySelector(`[data-err="day-${fs.dataset.day}"]`).textContent = error && !error.startsWith("Chọn") ? error : "";
    for (const row of fs.querySelectorAll(".time-row:not(.is-removed)")) {
      row.classList.toggle("is-changed", rowTime(row) !== row.dataset.orig);
    }
  }
  for (const name of TEXT_FIELDS) {
    const el = root.querySelector(`[name="${name}"]`);
    el.closest(".field").classList.toggle("is-changed", norm(el.value) !== norm(current[name]));
  }
}

// ---------- Thao tác ----------

function toggleRemoved(row) {
  if (!row.dataset.orig) {
    row.remove();
    return;
  }
  const removed = !row.classList.contains("is-removed");
  row.outerHTML = rowHtml({ time: row.dataset.orig, orig: row.dataset.orig, removed });
}

// Chạm vào một giờ lễ thì hiện dấu X đỏ nhỏ bên cạnh để xoá; chạm chỗ khác thì ẩn.
function setActiveRow(root, row) {
  for (const r of root.querySelectorAll(".time-row.is-active")) if (r !== row) r.classList.remove("is-active");
  row?.classList.add("is-active");
}

// Kéo nút ⋮⋮ lên xuống để đổi chỗ giờ lễ. Hàng bị vượt qua trượt mượt vào chỗ mới (FLIP).
// Phím mũi tên lên/xuống trên nút ⋮⋮ cũng đổi chỗ.
function slide(el, fromY) {
  if (!fromY || reducedMotion()) return;
  el.animate([{ transform: `translateY(${fromY}px)` }, { transform: "translateY(0)" }],
    { duration: 220, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)" });
}

function swapWith(row, sib, up) {
  const sibTop = sib.getBoundingClientRect().top;
  const rowTop = row.getBoundingClientRect().top;
  if (up) sib.before(row); else sib.after(row);
  slide(sib, sibTop - sib.getBoundingClientRect().top);
  return row.getBoundingClientRect().top - rowTop;
}

function startDrag(e, handle) {
  const row = handle.closest(".time-row");
  e.preventDefault();
  handle.setPointerCapture(e.pointerId);
  row.classList.add("is-dragging");
  let lastY = e.clientY;
  let offset = 0;
  const move = (ev) => {
    offset += ev.clientY - lastY;
    lastY = ev.clientY;
    const up = offset < 0;
    const sib = up ? row.previousElementSibling : row.nextElementSibling;
    if (sib && Math.abs(offset) > sib.offsetHeight / 2) offset -= swapWith(row, sib, up);
    row.style.transform = `translateY(${offset}px)`;
  };
  const end = () => {
    handle.removeEventListener("pointermove", move);
    row.classList.remove("is-dragging");
    row.style.transform = "";
    slide(row, offset);
  };
  handle.addEventListener("pointermove", move);
  handle.addEventListener("pointerup", end, { once: true });
  handle.addEventListener("pointercancel", end, { once: true });
}

function moveByKey(e) {
  const row = e.target.closest(".time-row");
  const up = e.key === "ArrowUp";
  const sib = up ? row.previousElementSibling : row.nextElementSibling;
  if (!sib) return;
  e.preventDefault();
  slide(row, -swapWith(row, sib, up));
  e.target.focus();
}

function addRow(fieldset) {
  fieldset.querySelector(".times").insertAdjacentHTML("beforeend", rowHtml({ time: "", orig: "", removed: false }));
  fieldset.querySelector(".time-row:last-child .sel-h").focus();
}

function copyMonday(root, current) {
  const monday = readDay(root.querySelector('.day[data-day="0"]')).times;
  for (const day of COPY_TARGETS) {
    root.querySelector(`.day[data-day="${day}"] .times`).innerHTML = rowsFor(monday, current.masses[day]).map(rowHtml).join("");
  }
}

function onClick(e, root, current) {
  const btn = e.target.closest("[data-act]");
  if (!btn) return false;
  const act = btn.dataset.act;
  if (act === "remove") toggleRemoved(btn.closest(".time-row"));
  else if (act === "add") addRow(btn.closest(".day"));
  else if (act === "copy-monday") copyMonday(root, current);
  return true;
}

// Mở một mục thì cuộn mục đó lên đầu màn hình (chừa chỗ cho thanh trên cùng bằng scroll-margin trong CSS).
function scrollOnOpen(summary) {
  requestAnimationFrame(() => {
    if (summary.parentElement.open) summary.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" });
  });
}

// opts.start: giá trị điền sẵn (mặc định = current); opts.open: id các mục mở sẵn; opts.onChange: gọi khi đổi ô.
export function renderUpdateForm(root, { current, start = current, open = [], onChange = () => {} }) {
  root.innerHTML = SECTIONS.map((s) => sectionHtml(s, current, start, open.includes(s.id))).join("");
  const changed = () => { refreshMarks(root, current); onChange(); };
  root.addEventListener("click", (e) => {
    if (e.target.closest("summary")) scrollOnOpen(e.target.closest("summary"));
    else if (onClick(e, root, current)) changed();
    else setActiveRow(root, e.target.closest(".time-row:not(.is-removed)"));
  });
  root.addEventListener("focusin", (e) => {
    if (e.target.matches(".time-row select")) setActiveRow(root, e.target.closest(".time-row"));
  });
  root.addEventListener("pointerdown", (e) => {
    const handle = e.target.closest(".drag-handle");
    if (handle && !handle.disabled) startDrag(e, handle);
  });
  root.addEventListener("keydown", (e) => {
    if (e.target.matches(".drag-handle") && (e.key === "ArrowUp" || e.key === "ArrowDown")) moveByKey(e);
  });
  root.addEventListener("change", changed);
  root.addEventListener("input", changed);
  refreshMarks(root, current);
}

export function sectionsWithChanges(changes) {
  return SECTIONS.filter((s) => s.fields.some((f) => f in changes)).map((s) => s.id);
}

// ---------- Lỗi ----------

const PYDANTIC_PREFIX = /^(Value error|Assertion failed), /;
const SENDER_FIELDS = ["sender_name", "sender_email", "note"];

// detail của lỗi 422 từ FastAPI -> {tên ô: thông báo tiếng Việt}.
export function serverFieldErrors(detail) {
  if (!Array.isArray(detail)) return {};
  const out = {};
  for (const d of detail) {
    const loc = d.loc.filter((x) => x !== "body" && x !== "payload");
    const name = loc[0] in FIELD_LABELS || SENDER_FIELDS.includes(loc[0]) ? loc[0] : "form";
    const msg = d.type === "string_too_long" ? "Nội dung quá dài."
      : PYDANTIC_PREFIX.test(d.msg) ? d.msg.replace(PYDANTIC_PREFIX, "") : "Thông tin chưa đúng.";
    out[name] ??= msg;
  }
  return out;
}

// Hiện lỗi dưới từng ô, mở mục chứa ô lỗi, cuộn tới và focus ô lỗi đầu tiên. Trả về false nếu không ô nào khớp.
export function showErrors(root, errors) {
  root.querySelectorAll("[data-err]").forEach((el) => { el.textContent = ""; });
  const shown = Object.entries(errors)
    .map(([name, msg]) => {
      const el = root.querySelector(`[data-err="${name}"]`);
      if (el) el.textContent = msg;
      return el;
    })
    .filter(Boolean);
  const first = shown[0];
  if (!first) return false;
  const details = first.closest("details");
  if (details) details.open = true;
  const target = first.closest(".field, .day, .form-section") || first;
  target.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" });
  (target.querySelector(":invalid") || target.querySelector("input, textarea, select"))?.focus({ preventScroll: true });
  return true;
}

// Ẩn thanh nút dính đáy khi bàn phím đang mở, để thanh không che ô đang gõ.
export function hideBarWhileTyping() {
  const vv = window.visualViewport;
  if (!vv) return;
  const update = () => {
    const typing = document.activeElement?.matches("input:not([type=hidden]), textarea");
    document.body.classList.toggle("keyboard-open", Boolean(typing) && window.innerHeight - vv.height > 150);
  };
  vv.addEventListener("resize", update);
  document.addEventListener("focusin", update);
  document.addEventListener("focusout", () => setTimeout(update, 100));
}
