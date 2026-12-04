// Trang đề nghị cập nhật: form điền sẵn dữ liệu hiện tại, không tài khoản, không ô bắt buộc.
// Thiết kế cho điện thoại trước và cho người cao tuổi (chữ to, nút có chữ, nút Gửi dính đáy màn hình).
import { fetchFormData, postJson } from "./api.js";
import { churchUrl, esc } from "./format.js";
import "./fx.js";
import {
  hideBarWhileTyping, readUpdateForm, renderUpdateForm, sectionsWithChanges, serverFieldErrors, showErrors,
} from "./update-form.js";

const SECTION_IDS = ["gio-le", "giai-toi", "luoc-su"];
const SENDER_FIELDS = ["note", "sender_name", "sender_role", "sender_email"];
const NO_CHANGE = "Bạn chưa thay đổi thông tin nào.";
const OFFLINE = "Chưa gửi được, bạn bấm Gửi lại nhé.";

const params = new URLSearchParams(location.search);
const slug = params.get("church");
const muc = SECTION_IDS.includes(params.get("muc")) ? params.get("muc") : "gio-le";
const page = document.getElementById("page");
const draftKey = `de-nghi:${slug}`;

function renderMessage(title, text, link) {
  page.innerHTML = `
    <section class="message-state">
      <h1>${esc(title)}</h1>
      <p>${esc(text)}</p>
      <a class="btn btn-primary btn-big" href="${esc(link.href)}">${esc(link.label)}</a>
    </section>`;
  document.body.classList.remove("has-bar");
}

function senderHtml() {
  return `
    <div class="field field-note">
      <label for="f-note">Ghi chú thêm (nếu có)</label>
      <p class="hint" id="f-note-hint">Điều gì form chưa có chỗ nhập, bạn ghi vào đây.</p>
      <textarea id="f-note" name="note" rows="3" maxlength="1000" aria-describedby="f-note-hint"></textarea>
      <p class="field-error" data-err="note" role="alert"></p>
    </div>
    <details class="form-section">
      <summary><span class="summary-title">Thông tin của bạn (nếu muốn)</span><span class="summary-hint">(bấm mở)</span></summary>
      <div class="section-body">
        <div class="field">
          <label for="f-sender_name">Họ tên</label>
          <input id="f-sender_name" name="sender_name" type="text" autocomplete="name" maxlength="100">
          <p class="field-error" data-err="sender_name" role="alert"></p>
        </div>
        <div class="field">
          <label for="f-sender_role">Bạn là</label>
          <select id="f-sender_role" name="sender_role">
            <option value="">(Không chọn)</option>
            <option value="linh-muc">Linh mục</option>
            <option value="thu-ky">Thư ký giáo xứ</option>
            <option value="ban-hanh-giao">Ban hành giáo</option>
            <option value="giao-dan">Giáo dân</option>
            <option value="khac">Khác</option>
          </select>
        </div>
        <div class="field">
          <label for="f-sender_email">Email của bạn</label>
          <p class="hint" id="f-sender_email-hint">Để báo cho bạn khi thông tin được cập nhật.</p>
          <input id="f-sender_email" name="sender_email" type="email" inputmode="email" autocomplete="email"
                 autocapitalize="off" spellcheck="false" maxlength="200" aria-describedby="f-sender_email-hint">
          <p class="field-error" data-err="sender_email" role="alert"></p>
        </div>
      </div>
    </details>
    <div class="hp" aria-hidden="true">
      <label for="f-website_hp">Để trống ô này</label>
      <input id="f-website_hp" name="website_hp" type="text" tabindex="-1" autocomplete="off">
    </div>`;
}

function pageHtml(data) {
  return `
    <header class="form-intro">
      <h1>Đề nghị cập nhật</h1>
      <p class="form-church">${esc(data.name)}</p>
      <p class="lead">Bạn chỉ cần sửa chỗ chưa đúng, rồi bấm “Gửi đề nghị” ở cuối trang.
        Thông tin sẽ được kiểm duyệt trước khi hiển thị.</p>
    </header>
    <form id="update-form" novalidate>
      <div id="fields"></div>
      ${senderHtml()}
      <p class="form-status" data-err="form" role="alert"></p>
      <div class="action-bar">
        <button id="send-btn" class="btn btn-primary btn-big" type="submit">Gửi đề nghị</button>
      </div>
    </form>`;
}

// ---------- Nháp: điện thoại hay tự tải lại tab khi người dùng chuyển sang ứng dụng khác ----------

function loadDraft() {
  try {
    return JSON.parse(sessionStorage.getItem(draftKey)) || null;
  } catch {
    return null;
  }
}

function saveDraft(form, current) {
  const extra = Object.fromEntries(SENDER_FIELDS.map((n) => [n, form.elements[n].value]));
  try {
    sessionStorage.setItem(draftKey, JSON.stringify({ values: readUpdateForm(form, current).values, extra }));
  } catch {
    // Hết chỗ hoặc chế độ ẩn danh: bỏ qua nháp, form vẫn dùng được.
  }
}

// ---------- Gửi ----------

function readSender(form) {
  return Object.fromEntries([...SENDER_FIELDS, "website_hp"].map((n) => [n, form.elements[n].value.trim()]));
}

function setBusy(form, busy) {
  const btn = form.querySelector("#send-btn");
  btn.disabled = busy;
  btn.textContent = busy ? "Đang gửi…" : "Gửi đề nghị";
}

function showThanks(message, data) {
  sessionStorage.removeItem(draftKey);
  renderMessage("Cảm ơn bạn!", message.replace(/^Cảm ơn bạn!\s*/, ""),
    { href: churchUrl(data.slug), label: "Về trang nhà thờ" });
  page.querySelector("h1").setAttribute("tabindex", "-1");
  page.querySelector("h1").focus();
  window.scrollTo(0, 0);
}

function handleSendError(form, err) {
  if (err.status === 0) return showErrors(form, { form: OFFLINE });
  const fieldErrors = serverFieldErrors(err.detail);
  if (!showErrors(form, Object.keys(fieldErrors).length ? fieldErrors : { form: err.message })) {
    showErrors(form, { form: err.message });
  }
}

async function submit(form, data) {
  const { changes, errors } = readUpdateForm(form, data.values);
  const sender = readSender(form);
  if (Object.keys(errors).length) return showErrors(form, errors);
  if (!Object.keys(changes).length && !sender.note) return showErrors(form, { form: NO_CHANGE });
  showErrors(form, {});
  setBusy(form, true);
  try {
    const body = { church_id: data.church_id, section: muc, payload: changes, ...sender };
    const res = await postJson("/api/de-nghi", body, "Chưa gửi được, bạn thử lại sau ít phút.");
    showThanks(res.message, data);
  } catch (err) {
    setBusy(form, false);
    handleSendError(form, err);
  }
}

// ---------- Khởi động ----------

function mountForm(data) {
  const draft = loadDraft();
  const start = draft ? { ...data.values, ...draft.values } : data.values;
  page.innerHTML = pageHtml(data);
  document.body.classList.add("has-bar");
  const form = page.querySelector("#update-form");
  const fields = form.querySelector("#fields");
  renderUpdateForm(fields, { current: data.values, start, open: [muc], onChange: () => saveDraft(form, data.values) });
  for (const id of sectionsWithChanges(readUpdateForm(fields, data.values).changes)) {
    fields.querySelector(`[data-section="${id}"]`).open = true;  // mở mục có sửa dở trong nháp
  }
  for (const [name, value] of Object.entries(draft?.extra || {})) form.elements[name].value = value;
  form.addEventListener("input", () => saveDraft(form, data.values));
  // Phím "Đi"/Enter trên bàn phím điện thoại không được gửi form khi người dùng chưa xong.
  form.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.matches("input")) {
      e.preventDefault();
      e.target.blur();
    }
  });
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    if (!form.querySelector("#send-btn").disabled) submit(form, data);
  });
}

async function main() {
  hideBarWhileTyping();
  const toMap = { href: "/", label: "Về bản đồ" };
  if (!slug) return renderMessage("Không tìm thấy nhà thờ này", "Hãy mở trang nhà thờ rồi bấm “Đề nghị cập nhật”.", toMap);
  let data;
  try {
    data = await fetchFormData(slug);
  } catch (err) {
    return err.status === 404
      ? renderMessage("Không tìm thấy nhà thờ này", "Có thể đường dẫn đã cũ.", toMap)
      : renderMessage("Chưa tải được trang", err.message, { href: location.href, label: "Tải lại" });
  }
  document.getElementById("back-link").href = churchUrl(data.slug);
  document.title = `Đề nghị cập nhật – ${data.name} | Catholic Near Me`;
  mountForm(data);
}

main();
