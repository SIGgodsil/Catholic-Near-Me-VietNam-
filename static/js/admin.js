// Trang quản trị: duyệt / từ chối / hoàn tác đề nghị cập nhật. Dùng được trên điện thoại: danh sách là thẻ,
// so sánh xếp dọc, nút chính trên thanh dính đáy và luôn hỏi lại một lần trước khi làm.
// Đường dẫn trong trang: #/cho_duyet (danh sách theo trạng thái), #/de-nghi/12, #/de-nghi/12/sua.
import { getJson, postJson } from "./api.js";
import { churchUrl, esc } from "./format.js";
import { toast } from "./fx.js";
import {
  DAY_NAMES, FIELD_LABELS, hideBarWhileTyping, readUpdateForm, renderUpdateForm, sectionsWithChanges,
  serverFieldErrors, showErrors,
} from "./update-form.js";

const STATUSES = { cho_duyet: "Chờ duyệt", da_duyet: "Đã duyệt", tu_choi: "Từ chối", hoan_tac: "Đã hoàn tác" };
const SECTION_NAMES = { "gio-le": "Giờ lễ", "giai-toi": "Giải tội & chầu", "luoc-su": "Lược sử & liên lạc" };
const ROLES = { "linh-muc": "Linh mục", "thu-ky": "Thư ký giáo xứ", "ban-hanh-giao": "Ban hành giáo", "giao-dan": "Giáo dân", khac: "Khác" };
const DAY_ORDER = ["6", "0", "1", "2", "3", "4", "5"];

const page = document.getElementById("page");
const bar = document.getElementById("action-bar");
let csrf = "";

// ---------- Gọi API ----------

async function call(promise) {
  try {
    return await promise;
  } catch (err) {
    if (err.status === 401) showLogin();
    throw err;
  }
}

const get = (url) => call(getJson(url, "Không tải được dữ liệu."));
const post = (url, body = {}) => call(postJson(url, body, "Chưa thực hiện được.", { "X-CSRF-Token": csrf }));

const when = (iso) => (iso ? new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" }) : "");

// Thanh có thể xuống hai dòng trên màn hình hẹp: chừa cuối trang đúng bằng chiều cao thật của thanh.
function setBar(html = "") {
  bar.innerHTML = html;
  document.body.classList.toggle("has-bar", Boolean(html));
  document.body.style.setProperty("--bar-h", `${bar.offsetHeight}px`);
}

function showFailure(err) {
  if (err.status !== 401) toast(err.message);
}

// Hỏi lại một lần trên thanh đáy trước khi làm (tránh bấm nhầm trên màn hình cảm ứng).
function confirmOnBar(question, label, action, restore) {
  setBar(`
    <p class="bar-question">${esc(question)}</p>
    <button type="button" class="btn btn-secondary btn-big" data-bar="no">Thôi</button>
    <button type="button" class="btn btn-primary btn-big" data-bar="yes">${esc(label)}</button>`);
  bar.querySelector('[data-bar="no"]').onclick = restore;
  bar.querySelector('[data-bar="yes"]').onclick = async (e) => {
    e.currentTarget.disabled = true;
    try {
      await action();
    } catch (err) {
      showFailure(err);
      restore();
    }
  };
}

// ---------- Đăng nhập ----------

function showLogin() {
  setBar();
  page.innerHTML = `
    <h1>Đăng nhập quản trị</h1>
    <form id="login" novalidate>
      <div class="field">
        <label for="password">Mật khẩu</label>
        <input id="password" name="password" type="password" autocomplete="current-password" required>
        <p class="field-error" data-err="password" role="alert"></p>
      </div>
      <button class="btn btn-primary btn-big" type="submit">Đăng nhập</button>
    </form>`;
  const form = page.querySelector("#login");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      csrf = (await postJson("/api/quan-tri/dang-nhap", { password: form.password.value }, "Chưa đăng nhập được.")).csrf;
      route();
    } catch (err) {
      showErrors(form, { password: err.message });
    }
  });
}

// ---------- Danh sách ----------

function cardHtml(r) {
  const fields = r.fields.map((f) => `<span class="pill">${esc(FIELD_LABELS[f] || f)}</span>`).join("");
  const sender = [r.sender_name, ROLES[r.sender_role]].filter(Boolean).join(", ");
  return `
    <li><a class="req-card" href="#/de-nghi/${r.id}">
      <strong>${esc(r.name)}</strong>
      <p class="req-meta">${esc(r.diocese || "")}</p>
      <p class="req-meta">${fields}${r.has_note ? '<span class="pill">Có ghi chú</span>' : ""}</p>
      <p class="req-meta">Mục ${esc(SECTION_NAMES[r.section] || r.section)} · gửi ${esc(when(r.created_at))}${sender ? ` · ${esc(sender)}` : ""}</p>
    </a></li>`;
}

async function showList(status) {
  setBar();
  const data = await get(`/api/quan-tri/de-nghi?status=${status}`);
  const tabs = Object.entries(STATUSES).map(([s, label]) =>
    `<a class="tab" href="#/${s}"${s === status ? ' aria-current="page"' : ""}>${label} (${data.counts[s] || 0})</a>`).join("");
  page.innerHTML = `
    <div class="admin-head"><h1>Đề nghị cập nhật</h1><button type="button" class="text-btn" id="logout">Đăng xuất</button></div>
    <nav class="tabs" aria-label="Trạng thái">${tabs}</nav>
    ${data.items.length ? `<ul class="cards">${data.items.map(cardHtml).join("")}</ul>`
      : '<p class="empty-list">Không có đề nghị nào.</p>'}`;
  page.querySelector("#logout").onclick = async () => {
    await post("/api/quan-tri/dang-xuat").catch(() => {});
    csrf = "";
    showLogin();
  };
}

// ---------- So sánh ----------

const valueHtml = (v) => (v ? esc(v) : '<span class="empty-val">(trống)</span>');
const timesHtml = (times) => (times?.length ? esc(times.join(", ")) : '<span class="empty-val">không có lễ</span>');

// Cách hiển thị một đề nghị: so với gì, và nội dung nào (bản admin đã duyệt nếu có, nếu không là bản người gửi).
function view(d) {
  const pending = d.status === "cho_duyet";
  return {
    before: pending ? d.current || d.snapshot : d.snapshot,
    beforeLabel: pending ? "Hiện tại" : "Lúc gửi",
    proposal: d.approved_payload || d.payload,
    proposalLabel: d.approved_payload ? "Đã duyệt" : "Đề nghị",
  };
}

function rowsHtml(v, before, proposed, hasProposal) {
  return `<p class="cmp-row"><b>${v.beforeLabel}</b>${before}</p>
    ${hasProposal ? `<p class="cmp-row is-new"><b>${v.proposalLabel}</b>${proposed}</p>` : ""}`;
}

function massesCard(v) {
  const { before: { masses: before }, proposal: { masses: proposed } } = v;
  const days = DAY_ORDER.filter((d) => !proposed || (before[d] || []).join() !== proposed[d].join());
  const body = days.map((d) => `
    <div class="cmp-day"><span>${DAY_NAMES[d]}</span>
      ${rowsHtml(v, timesHtml(before[d]), proposed && timesHtml(proposed[d]), Boolean(proposed))}</div>`).join("");
  return `<li><h3>${FIELD_LABELS.masses}</h3>${body || '<p class="empty-val">Không khác</p>'}</li>`;
}

function compareHtml(d, showAll) {
  const v = view(d);
  const keys = showAll ? Object.keys(FIELD_LABELS) : Object.keys(v.proposal);
  return keys.map((k) => (k === "masses" ? massesCard(v)
    : `<li><h3>${FIELD_LABELS[k]}</h3>${rowsHtml(v, valueHtml(v.before[k]), valueHtml(v.proposal[k]), k in v.proposal)}</li>`)).join("");
}

// ---------- Chi tiết ----------

function detailHtml(d) {
  const sender = [d.sender_name, ROLES[d.sender_role], d.sender_email].filter(Boolean).map(esc).join(" · ");
  const link = d.church.slug ? `<a class="text-link" href="${esc(churchUrl(d.church.slug))}" target="_blank" rel="noopener">Mở trang nhà thờ</a>` : "";
  const hasPayload = Object.keys(view(d).proposal).length > 0;
  return `
    <a class="text-btn" href="#/${d.status}">‹ Danh sách</a>
    <header class="detail-head">
      <h1>${esc(d.church.name)}</h1>
      <p class="req-meta">${esc(STATUSES[d.status])} · gửi ${esc(when(d.created_at))}${d.decided_at ? ` · xử lý ${esc(when(d.decided_at))}` : ""}</p>
      ${link}
    </header>
    ${d.note ? `<div class="callout"><strong>Ghi chú của người gửi</strong>${esc(d.note)}</div>` : ""}
    ${d.stale && d.status === "cho_duyet" ? `<div class="callout is-warn"><strong>Dữ liệu đã đổi sau khi người này gửi</strong>Có đề nghị khác đã được duyệt. Xem kỹ cột "Hiện tại" trước khi duyệt.</div>` : ""}
    ${d.reject_reason ? `<div class="callout is-bad"><strong>Lý do từ chối</strong>${esc(d.reject_reason)}</div>` : ""}
    ${hasPayload ? `<ul class="compare" id="compare">${compareHtml(d, false)}</ul>
      <button type="button" class="btn-line" id="show-all">Xem tất cả thông tin</button>`
      : '<p class="empty-list">Người gửi không sửa ô nào, chỉ để lại ghi chú.</p>'}
    <p class="sender"><b>Người gửi:</b> ${sender || "không để lại thông tin"}</p>
    <div id="reason-slot"></div>`;
}

function detailBar(d) {
  if (d.status === "cho_duyet") {
    const approve = Object.keys(d.payload).length
      ? '<button type="button" class="btn btn-primary btn-big" data-bar="approve">Duyệt</button>' : "";
    return `${approve}
      <button type="button" class="btn btn-secondary btn-big" data-bar="edit">Sửa rồi duyệt</button>
      <button type="button" class="btn btn-danger btn-big" data-bar="reject">Từ chối</button>`;
  }
  return d.can_undo ? '<button type="button" class="btn btn-danger btn-big" data-bar="undo">Hoàn tác</button>' : "";
}

function showRejectForm(d, restore) {
  setBar();
  const slot = page.querySelector("#reason-slot");
  slot.innerHTML = `
    <form class="reason-box" novalidate>
      <div class="field">
        <label for="reason">Lý do từ chối</label>
        <p class="hint">${d.sender_email ? "Người gửi sẽ nhận được lý do này qua email." : "Người gửi không để lại email."}</p>
        <textarea id="reason" rows="3" maxlength="500"></textarea>
        <p class="field-error" data-err="reason" role="alert"></p>
      </div>
      <button type="submit" class="btn btn-danger is-solid btn-big">Xác nhận từ chối</button>
      <button type="button" class="btn-line" data-act="cancel">Thôi</button>
    </form>`;
  const form = slot.querySelector("form");
  form.querySelector('[data-act="cancel"]').onclick = () => { slot.innerHTML = ""; restore(); };
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const reason = form.reason.value.trim();
    if (!reason) return showErrors(form, { reason: "Cần nhập lý do." });
    try {
      await post(`/api/quan-tri/de-nghi/${d.id}/tu-choi`, { reason });
      toast("Đã từ chối đề nghị.");
      location.hash = "#/cho_duyet";
    } catch (err) {
      showErrors(form, { reason: err.message });
    }
  });
  form.scrollIntoView({ block: "start" });
  form.reason.focus({ preventScroll: true });
}

function wireDetailBar(d) {
  const restore = () => wireDetailBar(d);
  setBar(detailBar(d));
  const on = (name, fn) => { const b = bar.querySelector(`[data-bar="${name}"]`); if (b) b.onclick = fn; };
  on("approve", () => confirmOnBar("Duyệt đề nghị này?", "Duyệt", async () => {
    await post(`/api/quan-tri/de-nghi/${d.id}/duyet`);
    toast("Đã duyệt. Trang nhà thờ đã hiện thông tin mới.");
    location.hash = "#/cho_duyet";
  }, restore));
  on("edit", () => { location.hash = `#/de-nghi/${d.id}/sua`; });
  on("reject", () => showRejectForm(d, restore));
  on("undo", () => confirmOnBar("Hoàn tác lần duyệt này?", "Hoàn tác", async () => {
    await post(`/api/quan-tri/de-nghi/${d.id}/hoan-tac`);
    toast("Đã hoàn tác. Trang nhà thờ đã trở lại như trước.");
    location.hash = "#/da_duyet";
  }, restore));
}

async function showDetail(id) {
  const d = await get(`/api/quan-tri/de-nghi/${id}`);
  page.innerHTML = detailHtml(d);
  window.scrollTo(0, 0);
  const toggle = page.querySelector("#show-all");
  if (toggle) {
    toggle.onclick = () => {
      const all = toggle.dataset.all !== "1";
      toggle.dataset.all = all ? "1" : "";
      page.querySelector("#compare").innerHTML = compareHtml(d, all);
      toggle.textContent = all ? "Chỉ xem phần thay đổi" : "Xem tất cả thông tin";
    };
  }
  wireDetailBar(d);
}

// ---------- Sửa rồi duyệt ----------

async function showEdit(id) {
  const d = await get(`/api/quan-tri/de-nghi/${id}`);
  if (d.status !== "cho_duyet" || !d.current) {
    location.hash = `#/de-nghi/${id}`;
    return;
  }
  page.innerHTML = `
    <a class="text-btn" href="#/de-nghi/${id}">‹ Quay lại đề nghị</a>
    <h1>Sửa rồi duyệt</h1>
    <p class="form-church">${esc(d.church.name)}</p>
    ${d.note ? `<div class="callout"><strong>Ghi chú của người gửi</strong>${esc(d.note)}</div>` : ""}
    <form id="edit-form" novalidate><div id="fields"></div><p class="form-status" data-err="form" role="alert"></p></form>`;
  const form = page.querySelector("#edit-form");
  const fields = form.querySelector("#fields");
  const open = [d.section, ...sectionsWithChanges(d.payload)];
  renderUpdateForm(fields, { current: d.current, start: { ...d.current, ...d.payload }, open });
  setBar('<button type="button" class="btn btn-primary btn-big" data-bar="save">Duyệt bản đã sửa</button>');
  bar.querySelector('[data-bar="save"]').onclick = () => approveEdited(d, form, fields);
}

function approveEdited(d, form, fields) {
  const { changes, errors } = readUpdateForm(fields, d.current);
  if (Object.keys(errors).length) return showErrors(form, errors);
  if (!Object.keys(changes).length) return showErrors(form, { form: "Chưa có thay đổi nào so với dữ liệu hiện tại." });
  showErrors(form, {});
  const restore = () => {
    setBar('<button type="button" class="btn btn-primary btn-big" data-bar="save">Duyệt bản đã sửa</button>');
    bar.querySelector('[data-bar="save"]').onclick = () => approveEdited(d, form, fields);
  };
  confirmOnBar("Duyệt bản đã sửa này?", "Duyệt", async () => {
    try {
      await post(`/api/quan-tri/de-nghi/${d.id}/duyet`, { payload: changes });
    } catch (err) {
      const fieldErrors = serverFieldErrors(err.detail);
      if (Object.keys(fieldErrors).length && showErrors(form, fieldErrors)) return restore();
      throw err;
    }
    toast("Đã duyệt bản đã sửa.");
    location.hash = "#/cho_duyet";
  }, restore);
}

// ---------- Điều hướng ----------

async function route() {
  const m = location.hash.match(/^#\/de-nghi\/(\d+)(\/sua)?$/);
  const status = location.hash.slice(2);
  try {
    if (m) await (m[2] ? showEdit(Number(m[1])) : showDetail(Number(m[1])));
    else await showList(status in STATUSES ? status : "cho_duyet");
  } catch (err) {
    showFailure(err);
  }
}

async function main() {
  hideBarWhileTyping();
  window.addEventListener("hashchange", route);
  try {
    csrf = (await getJson("/api/quan-tri/phien", "Không kết nối được máy chủ.")).csrf;
  } catch (err) {
    if (err.status === 401) return showLogin();
    page.innerHTML = `<p class="form-status">${esc(err.message)}</p>`;
    return;
  }
  route();
}

main();
