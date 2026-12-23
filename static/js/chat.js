// Cửa sổ chat. Chỉ hỏi đáp trên dataset; gửi kèm vị trí nếu có (trang chủ: vị trí người dùng,
// trang chi tiết: vị trí nhà thờ đang xem). Bấm tên nhà thờ trong câu trả lời: mở trang chi tiết và
// ghim bản đồ trang chủ tới nhà thờ đó (khi quay lại). Nội dung chat giữ qua các trang trong cùng phiên.
// Khung chat được dựng bằng JS để trang chủ và trang chi tiết không phải lặp markup.
import { churchAskName, churchUrl, esc, formatDistance, safeUrl } from "./format.js";
import { state } from "./state.js";

const CONTEXT_KEY = "cnm-chat-context"; // ngữ cảnh câu hỏi nối tiếp do server trả về
const LOG_KEY = "cnm-chat-log"; // nội dung khung chat, để quay lại từ trang chi tiết vẫn thấy cuộc trò chuyện
const CHURCHES_KEY = "cnm-chat-churches"; // slug -> {name, lat, lon} của các nhà thờ bot đã nhắc
const FOCUS_KEY = "focusChurch"; // nhà thờ cần ghim trên bản đồ trang chủ (app.js đọc cùng khóa)
const CHURCH_PATH_RE = /^\/nha-tho\/[a-z0-9-]+$/;
const REQUEST_TIMEOUT_MS = 150_000;
const SLOW_HINT_MS = 12_000;
// Câu hỏi gợi ý khi người dùng chưa mở nhà thờ nào.
const EXAMPLES = ["Nhà thờ nào gần tôi có lễ tối nay?", "Giờ lễ nhà thờ Tân Định?", "Mùa Vọng là gì?"];

// Đang mở một nhà thờ (popup/thẻ trên bản đồ hoặc trang chi tiết): gợi ý hỏi về chính nhà thờ đó.
// Mẫu câu giống mục "Câu hỏi thường gặp" ở trang chi tiết (đã thử với chatbot thật).
function suggestions() {
  if (!state.church?.name) return EXAMPLES;
  const name = churchAskName(state.church);
  return [
    `Chúa Nhật nhà thờ ${name} có lễ mấy giờ?`,
    `Hôm nay nhà thờ ${name} còn lễ nào không?`,
    `Tối ngày thường nhà thờ ${name} có lễ lúc mấy giờ?`,
  ];
}

const CHAT_MARKUP = `
  <button id="chat-fab" class="chat-fab fx-ripple" type="button" aria-controls="chat-panel" aria-expanded="false">
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H8l-4 4V6a2 2 0 0 1 2-2zm3 6v2h2v-2H7zm4 0v2h2v-2h-2zm4 0v2h2v-2h-2z"/></svg>
    <span>Hỏi thêm</span>
  </button>
  <section id="chat-panel" class="chat-panel" aria-label="Trợ lý giờ lễ" hidden>
    <header class="chat-header">
      <div class="chat-title">
        <span class="chat-title-main">Trợ lý giờ lễ</span>
        <span id="chat-subtitle" class="chat-title-sub">Trả lời dựa trên dữ liệu có sẵn</span>
      </div>
      <button id="chat-reset" class="chat-icon-btn chat-icon-btn--reset" type="button" title="Bắt đầu hội thoại mới" aria-label="Bắt đầu hội thoại mới">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5V2L7 6l5 4V7a5 5 0 1 1-5 5H5a7 7 0 1 0 7-7z"/></svg>
      </button>
      <button id="chat-minimize" class="chat-icon-btn" type="button" title="Thu nhỏ" aria-label="Thu nhỏ cửa sổ chat">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 11h14v2H5z"/></svg>
      </button>
      <button id="chat-close" class="chat-icon-btn chat-icon-btn--close" type="button" title="Đóng" aria-label="Đóng cửa sổ chat">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.4 5 5 6.4 10.6 12 5 17.6 6.4 19l5.6-5.6 5.6 5.6 1.4-1.4-5.6-5.6L19 6.4 17.6 5 12 10.6z"/></svg>
      </button>
    </header>
    <div class="chat-body">
      <div id="chat-log" class="chat-log" role="log" aria-live="polite" aria-relevant="additions"></div>
      <form id="chat-form" class="chat-form" autocomplete="off">
        <label for="chat-input" class="sr-only">Câu hỏi</label>
        <textarea id="chat-input" rows="1" maxlength="500" placeholder="Hỏi về giờ lễ, nhà thờ…"></textarea>
        <button id="chat-send" class="btn btn-primary chat-send fx-ripple" type="submit" aria-label="Gửi câu hỏi">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 20.5 21 12 3 3.5 3 10l12 2-12 2z"/></svg>
        </button>
      </form>
    </div>
  </section>`;

if (!document.getElementById("chat-panel")) document.body.insertAdjacentHTML("beforeend", CHAT_MARKUP);

const els = {
  fab: document.getElementById("chat-fab"),
  panel: document.getElementById("chat-panel"),
  log: document.getElementById("chat-log"),
  form: document.getElementById("chat-form"),
  input: document.getElementById("chat-input"),
  send: document.getElementById("chat-send"),
  subtitle: document.getElementById("chat-subtitle"),
  minimize: document.getElementById("chat-minimize"),
  close: document.getElementById("chat-close"),
  reset: document.getElementById("chat-reset"),
};

let busy = false;

// ---------- Ngữ cảnh câu hỏi nối tiếp ----------
// Server không lưu gì (Vercel không giữ bộ nhớ giữa các lần gọi): server trả ngữ cảnh kèm câu trả lời,
// trình duyệt giữ lại và gửi kèm câu hỏi sau.

function loadContext() {
  try {
    return JSON.parse(sessionStorage.getItem(CONTEXT_KEY) || "null");
  } catch {
    return null;
  }
}

let chatContext = loadContext();

function saveContext(ctx) {
  chatContext = ctx || null;
  try {
    if (chatContext) sessionStorage.setItem(CONTEXT_KEY, JSON.stringify(chatContext));
    else sessionStorage.removeItem(CONTEXT_KEY);
  } catch {
    // Trình duyệt chặn storage: vẫn chat được, chỉ mất ngữ cảnh khi tải lại trang.
  }
}

function storageJson(key, fallback) {
  try {
    return JSON.parse(sessionStorage.getItem(key) || "null") ?? fallback;
  } catch {
    return fallback;
  }
}

function storagePut(key, value) {
  try {
    sessionStorage.setItem(key, typeof value === "string" ? value : JSON.stringify(value));
  } catch {
    // Storage đầy hoặc bị chặn: chỉ mất phần nhớ qua trang.
  }
}

const knownChurches = storageJson(CHURCHES_KEY, {});

function rememberChurches(list = []) {
  for (const c of list) {
    if (c?.slug && Number.isFinite(c.lat) && Number.isFinite(c.lon)) {
      knownChurches[c.slug] = { name: c.name, lat: c.lat, lon: c.lon };
    }
  }
  storagePut(CHURCHES_KEY, knownChurches);
}

const saveLog = () => storagePut(LOG_KEY, els.log.innerHTML);

// ---------- Hiển thị markdown đơn giản do bot sinh ra (đã escape trước) ----------

function churchLink(label, slug) {
  return `<a class="chat-church" href="${esc(churchUrl(slug))}" data-slug="${esc(slug)}">${label}</a>`;
}

function inline(text) {
  return esc(text)
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label, href) => {
      if (CHURCH_PATH_RE.test(href)) return churchLink(label, href.slice("/nha-tho/".length));
      const url = safeUrl(href.replace(/&amp;/g, "&"));
      if (!url) return label;
      const shown = label.startsWith("http") ? new URL(url).hostname : label;
      return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${shown}</a>`;
    })
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[\s(])_(.+?)_(?=$|[\s.,:;)])/g, "$1<em>$2</em>");
}

function renderMarkdown(text) {
  return text
    .split(/\n{2,}/)
    .map((block) => {
      let html = "";
      let list = [];
      const flush = () => {
        if (list.length) html += `<ul>${list.map((li) => `<li>${inline(li)}</li>`).join("")}</ul>`;
        list = [];
      };
      for (const line of block.split("\n")) {
        if (line.startsWith("- ")) list.push(line.slice(2));
        else {
          flush();
          html += `<p>${inline(line)}</p>`;
        }
      }
      flush();
      return html;
    })
    .join("");
}

function renderTable(rows) {
  if (!rows?.length) return "";
  const items = rows
    .map((r) => {
      const src = safeUrl(r["Nguồn"]);
      return `<li>
        <strong>${r.slug ? churchLink(esc(r["Nhà thờ"]), r.slug) : esc(r["Nhà thờ"])}</strong>${r["Khoảng cách"] ? ` <span class="chat-dist">${esc(r["Khoảng cách"])}</span>` : ""}
        ${r["Địa chỉ"] ? `<div class="chat-muted">${esc(r["Địa chỉ"])}</div>` : ""}
        ${r["Giờ lễ"] ? `<div>${esc(r["Giờ lễ"])}</div>` : ""}
        ${src ? `<a href="${esc(src)}" target="_blank" rel="noopener noreferrer">Nguồn</a>` : ""}
      </li>`;
    })
    .join("");
  return `<ol class="chat-table">${items}</ol>`;
}

// ---------- Tin nhắn ----------

function addMessage(role, html, extraClass = "") {
  const div = document.createElement("div");
  div.className = `msg msg-${role}${extraClass ? ` ${extraClass}` : ""}`;
  div.innerHTML = html;
  els.log.append(div);
  els.log.scrollTop = els.log.scrollHeight;
  if (!extraClass.includes("is-typing")) saveLog();
  return div;
}

function welcomeHtml() {
  const chips = suggestions()
    .map((q) => `<button type="button" class="chat-chip fx-ripple">${esc(q)}</button>`)
    .join("");
  return `<p>Xin chào! Mình giúp tra cứu nhà thờ và giờ lễ ở Sài Gòn và 11 giáo phận từ Nha Trang tới Cà Mau (theo dữ liệu có sẵn).</p>
     <p class="chat-hint">Chat có thể trả lời các thông tin khác về Công giáo.</p>
     <p>Bạn có thể hỏi:</p><div class="chat-chips">${chips}</div>`;
}

function welcome() {
  addMessage("bot", welcomeHtml(), "msg-welcome");
}

// Mở lại khung chat: câu hỏi gợi ý theo nhà thờ người dùng đang mở lúc này.
function refreshWelcome() {
  // Lời chào lưu từ bản cũ chưa có lớp msg-welcome: nhận ra qua các nút gợi ý ở tin đầu tiên.
  const first = els.log.firstElementChild;
  const msg = els.log.querySelector(".msg-welcome") || (first?.querySelector(".chat-chips") ? first : null);
  if (!msg) return;
  msg.classList.add("msg-welcome");
  msg.innerHTML = welcomeHtml();
  saveLog();
}

els.log.addEventListener("click", (e) => {
  const chip = e.target.closest(".chat-chip");
  if (chip && !busy) ask(chip.textContent);
  const link = e.target.closest("a.chat-church");
  if (link && !e.ctrlKey && !e.metaKey && !e.shiftKey) openChurchFromChat(e, link);
});

// Bấm tên nhà thờ: ghim bản đồ tới nhà thờ đó (trang chủ ghim ngay, và ghim lại khi quay về từ trang chi tiết)
// rồi mở trang chi tiết trong cùng tab (người cao tuổi dễ lạc khi có tab mới).
function openChurchFromChat(e, link) {
  const slug = link.dataset.slug;
  const c = knownChurches[slug];
  if (c) {
    const focus = { slug, ...c };
    storagePut(FOCUS_KEY, focus);
    document.dispatchEvent(new CustomEvent("chat:church", { detail: focus }));
  }
  saveLog();
  e.preventDefault();
  location.href = link.href;
}

// Bán kính cho câu hỏi "gần tôi": trang chủ lấy từ thanh trượt; trang chi tiết lấy lựa chọn đã lưu
// (lần tìm gần nhất trong phiên, nếu không có thì lựa chọn nhớ trong localStorage).
function currentRadiusKm() {
  if (state.radiusKm) return state.radiusKm;
  try {
    const last = JSON.parse(sessionStorage.getItem("lastLocation") || "null");
    if (last?.radiusKm > 0) return last.radiusKm;
    const saved = Number(localStorage.getItem("radiusKm"));
    if (saved > 0) return saved;
  } catch {
    // Storage bị chặn: để server dùng bán kính mặc định.
  }
  return null;
}

function updateSubtitle() {
  const loc = state.location;
  const radius = currentRadiusKm();
  els.subtitle.textContent = loc
    ? `${loc.chatLabel || "Đang dùng vị trí"}: ${loc.label || "vị trí của bạn"}` +
      (radius ? `, bán kính ${formatDistance(radius)}` : "")
    : "Trả lời dựa trên dữ liệu có sẵn";
}

document.addEventListener("chat:context", updateSubtitle);

// ---------- Gửi câu hỏi ----------

function setBusy(value) {
  busy = value;
  els.send.disabled = value;
  els.input.setAttribute("aria-busy", String(value));
}

async function ask(question) {
  const text = question.trim();
  if (!text || busy) return;
  addMessage("user", `<p>${esc(text)}</p>`);
  els.input.value = "";
  autosize();
  setBusy(true);
  updateSubtitle();

  const typing = addMessage(
    "bot",
    `<span class="typing-dots" aria-hidden="true"><i></i><i></i><i></i></span><span class="typing-text">Đang trả lời…</span>`,
    "is-typing",
  );
  const slowHint = setTimeout(() => {
    typing.querySelector(".typing-text").textContent = "Đang trả lời… (lần đầu có thể mất vài chục giây)";
  }, SLOW_HINT_MS);
  const ctrl = new AbortController();
  const timeout = setTimeout(() => ctrl.abort(), REQUEST_TIMEOUT_MS);

  const body = { message: text, context: chatContext };
  if (state.location) Object.assign(body, { lat: state.location.lat, lon: state.location.lon });
  const radius = currentRadiusKm();
  if (radius) body.radius_km = radius;

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: ctrl.signal,
    });
    const data = await res.json().catch(() => null);
    typing.remove();
    if (!res.ok) {
      const detail = typeof data?.detail === "string" ? data.detail : "Trợ lý đang gặp sự cố. Bạn thử lại sau nhé.";
      addMessage("bot", `<p>${esc(detail)}</p>`, "is-error");
      return;
    }
    saveContext(data.context);
    rememberChurches(data.churches);
    addMessage("bot", renderMarkdown(data.reply) + renderTable(data.table));
  } catch (err) {
    typing.remove();
    const msg =
      err.name === "AbortError"
        ? "Trợ lý trả lời quá lâu. Có thể máy đang bận, bạn thử hỏi lại sau ít phút nhé."
        : "Không kết nối được máy chủ. Kiểm tra server còn chạy không rồi thử lại.";
    addMessage("bot", `<p>${esc(msg)}</p>`, "is-error");
  } finally {
    clearTimeout(slowHint);
    clearTimeout(timeout);
    setBusy(false);
    els.input.focus();
  }
}

els.form.addEventListener("submit", (e) => {
  e.preventDefault();
  ask(els.input.value);
});

els.input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    ask(els.input.value);
  }
});

function autosize() {
  els.input.style.height = "auto";
  els.input.style.height = `${Math.min(els.input.scrollHeight, 120)}px`;
  els.input.style.overflowY = els.input.scrollHeight > 120 ? "auto" : "hidden";
}
els.input.addEventListener("input", autosize);

// ---------- Mở / thu nhỏ / đóng ----------

const phone = matchMedia("(max-width: 860px)");

// Điện thoại: khung chat toàn màn hình, co theo phần còn lại khi bàn phím hiện lên.
if (window.visualViewport) {
  const fit = () => {
    els.panel.style.setProperty("--vvh", `${visualViewport.height}px`);
    els.panel.style.setProperty("--vvt", `${visualViewport.offsetTop}px`);
  };
  visualViewport.addEventListener("resize", fit);
  visualViewport.addEventListener("scroll", fit);
  fit();
}


function open() {
  els.panel.hidden = false;
  els.panel.classList.remove("is-opening");
  void els.panel.offsetWidth;
  els.panel.classList.add("is-opening");
  els.panel.classList.remove("is-minimized");
  els.fab.hidden = true;
  els.fab.setAttribute("aria-expanded", "true");
  updateSubtitle();
  if (!els.log.children.length) welcome();
  else refreshWelcome();
  // Điện thoại: không bật bàn phím ngay để người dùng thấy các câu hỏi gợi ý trước.
  if (phone.matches) els.panel.querySelector(".chat-icon-btn--close")?.focus({ preventScroll: true });
  else els.input.focus();
}

function close() {
  els.panel.hidden = true;
  els.fab.hidden = false;
  els.fab.setAttribute("aria-expanded", "false");
  els.fab.focus();
}

function toggleMinimize() {
  const minimized = els.panel.classList.toggle("is-minimized");
  els.minimize.setAttribute("aria-label", minimized ? "Mở rộng cửa sổ chat" : "Thu nhỏ cửa sổ chat");
  els.minimize.title = minimized ? "Mở rộng" : "Thu nhỏ";
  if (!minimized) els.input.focus();
}

async function resetConversation() {
  if (busy) return;
  saveContext(null);
  els.log.innerHTML = "";
  welcome();
  for (const k of Object.keys(knownChurches)) delete knownChurches[k];
  storagePut(CHURCHES_KEY, knownChurches);
  els.input.focus();
}

// Quay lại từ trang khác: hiện lại cuộc trò chuyện cũ (khung chat vẫn đóng để thấy bản đồ).
// Nội dung là HTML do chính trang này dựng (đã escape).
try {
  const savedLog = sessionStorage.getItem(LOG_KEY);
  if (savedLog) {
    els.log.innerHTML = savedLog;
    els.log.querySelectorAll(".is-typing").forEach((el) => el.remove());
  }
} catch {
  // Storage bị chặn: bắt đầu khung chat trống.
}

els.fab.addEventListener("click", open);
els.close.addEventListener("click", close);
els.minimize.addEventListener("click", toggleMinimize);
els.reset.addEventListener("click", resetConversation);
els.panel.querySelector(".chat-header").addEventListener("dblclick", toggleMinimize);
els.panel.addEventListener("keydown", (e) => {
  if (e.key === "Escape") close();
});

// API công khai: mở cửa sổ chat và tự gửi câu hỏi (chip "Câu hỏi thường gặp" ở trang chi tiết).
export function askInChat(question) {
  if (els.panel.hidden) open();
  else refreshWelcome();
  if (els.panel.classList.contains("is-minimized")) toggleMinimize();
  ask(question);
}

document.addEventListener("chat:ask", (e) => askInChat(e.detail?.question || ""));
