// Điều phối trang chủ: định vị GPS, ghim vị trí trên bản đồ, gọi API và hiển thị kết quả, tab Đã lưu.
import { fetchHealth, fetchNearby } from "./api.js";
import { churchUrl, directionsUrl, esc, formatDistance, nextMassHtml, nextMassText } from "./format.js";
import { reducedMotion, replay, toast } from "./fx.js";
import { createMap } from "./map.js";
import { scheduleRows } from "./popup.js";
import { isSaved, listSaved, onSavedChange, removeSaved } from "./saved.js";
import { state } from "./state.js";

const RADIUS_CHOICES_KM = [0.5, 1, 2, 3, 5];
const DEFAULT_RADIUS_KM = 3;
const RADIUS_STORAGE_KEY = "radiusKm";
const LAST_LOCATION_KEY = "lastLocation"; // sessionStorage, dùng chung với trang chi tiết
const POOR_ACCURACY_M = 500; // sai số GPS lớn hơn mức này thì gợi ý ghim vị trí
const GEO_OPTIONS = { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 };
const REFRESH_MS = 60_000; // cập nhật "còn X phút" và ghim lễ sắp diễn ra
const PIN_MIN_ZOOM = 15;

const els = {
  locateBtn: document.getElementById("locate-btn"),
  pinBtn: document.getElementById("pin-btn"),
  status: document.getElementById("status"),
  list: document.getElementById("church-list"),
  radiusChips: [...document.querySelectorAll(".radius-chip")],
  viewBtns: [...document.querySelectorAll(".view-btn")],
  mapCard: document.getElementById("map-card"),
  tabs: [document.getElementById("tab-results"), document.getElementById("tab-saved")],
  panels: [document.getElementById("panel-results"), document.getElementById("panel-saved")],
  tablist: document.querySelector(".tabs"),
  savedList: document.getElementById("saved-list"),
  savedCount: document.getElementById("saved-count"),
  mapEl: document.getElementById("map"),
  pinOverlay: document.getElementById("pin-overlay"),
  pinBar: document.getElementById("pin-bar"),
  pinConfirm: document.getElementById("pin-confirm"),
  pinCancel: document.getElementById("pin-cancel"),
};

// ---------- Lưu trữ an toàn (chế độ riêng tư có thể chặn) ----------

function storageGet(store, key) {
  try {
    return store.getItem(key);
  } catch {
    return null;
  }
}

function storageSet(store, key, value) {
  try {
    store.setItem(key, value);
  } catch {
    // Không lưu được thì chỉ áp dụng cho lần này.
  }
}

// ---------- Bán kính tìm (nhớ lựa chọn cho lần mở sau) ----------

function loadRadius() {
  const saved = Number(storageGet(localStorage, RADIUS_STORAGE_KEY));
  return RADIUS_CHOICES_KM.includes(saved) ? saved : DEFAULT_RADIUS_KM;
}

let radiusKm = loadRadius();
state.radiusKm = radiusKm;

// Báo cho cửa sổ chat cập nhật dòng "Đang dùng vị trí…, bán kính …".
const announceContext = () => document.dispatchEvent(new CustomEvent("chat:context"));

function showRadius() {
  for (const chip of els.radiusChips) {
    const on = Number(chip.dataset.km) === radiusKm;
    chip.setAttribute("aria-checked", String(on));
    chip.tabIndex = on ? 0 : -1;
  }
}
showRadius();

function setRadius(value) {
  if (value === radiusKm) return;
  radiusKm = value;
  state.radiusKm = value;
  showRadius();
  announceContext();
  storageSet(localStorage, RADIUS_STORAGE_KEY, String(value));
  const loc = state.location;
  if (loc) searchAround(loc.lat, loc.lon, loc);
  else showIntro();
}

els.radiusChips.forEach((chip, i) => {
  chip.addEventListener("click", () => setRadius(Number(chip.dataset.km)));
  // Nhóm radio: phím mũi tên chuyển lựa chọn.
  chip.addEventListener("keydown", (e) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const next = els.radiusChips[(i + step + els.radiusChips.length) % els.radiusChips.length];
    next.focus();
    setRadius(Number(next.dataset.km));
  });
});

const radiusText = () => formatDistance(radiusKm);

// Điện thoại (cùng ngưỡng với CSS): mỗi lúc một màn hình, bấm ghim hiện thẻ ở đáy thay cho popup.
const phoneQuery = matchMedia("(max-width: 860px)");
const isPhone = () => phoneQuery.matches;

// Nhà thờ đang mở trong popup/thẻ: chatbot gợi ý câu hỏi về nhà thờ này.
function selectChurch(id, c = null) {
  highlightListItem(id);
  state.church = c;
}

const map = createMap(els.mapEl, { onChurchSelect: selectChurch, onPinTap: showMapCard, useCard: isPhone, isSaved });

// ---------- Chuyển màn hình Danh sách | Bản đồ (điện thoại) ----------

const VIEW_KEY = "homeView"; // sessionStorage: quay lại từ trang chi tiết thì về đúng màn hình

function setView(view) {
  document.body.dataset.view = view;
  for (const btn of els.viewBtns) btn.setAttribute("aria-pressed", String(btn.dataset.view === view));
  storageSet(sessionStorage, VIEW_KEY, view);
  if (view === "list") hideMapCard();
  window.scrollTo(0, 0);
}

els.viewBtns.forEach((btn) => btn.addEventListener("click", () => setView(btn.dataset.view)));

// ---------- Thẻ nhà thờ ở đáy bản đồ (điện thoại) ----------

let cardChurchId = null;

function mapCardHtml(c) {
  return `
    <div class="pp">
      <button class="map-card-close" type="button" aria-label="Đóng thẻ">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.4 5 5 6.4 10.6 12 5 17.6 6.4 19l5.6-5.6 5.6 5.6 1.4-1.4-5.6-5.6L19 6.4 17.6 5 12 10.6z"/></svg>
        Đóng</button>
      <h3>${esc(c.name)}</h3>
      <p class="pp-sub">Cách ${formatDistance(c.distance_km)}</p>
      ${c.next_mass ? `<p class="pp-next"><span class="pp-next-dot" aria-hidden="true"></span>${esc(nextMassText(c.next_mass))}</p>` : ""}
      ${scheduleRows(c.summary)}
      <div class="pp-actions">
        <a class="btn btn-primary fx-ripple" href="${esc(churchUrl(c.slug))}">Xem nhà thờ này</a>
        <a class="btn btn-secondary fx-ripple" href="${esc(directionsUrl(c.lat, c.lon))}" target="_blank" rel="noopener noreferrer">Chỉ đường</a>
      </div>
    </div>`;
}

function showMapCard(c, { pan = true } = {}) {
  cardChurchId = c.id;
  state.church = c;
  els.mapCard.innerHTML = mapCardHtml(c);
  els.mapCard.hidden = false;
  if (!pan) return;
  // Đưa ghim vào giữa phần bản đồ còn trống: dưới chú thích, trên thẻ.
  const lmap = map.leaflet;
  const mapH = els.mapEl.clientHeight;
  const top = document.querySelector(".legend").getBoundingClientRect().bottom - els.mapEl.getBoundingClientRect().top;
  const bottom = mapH - els.mapCard.offsetHeight - 8;
  lmap.setView([c.lat, c.lon], Math.max(lmap.getZoom(), 15), { animate: false });
  lmap.panBy([0, mapH / 2 - (top + bottom) / 2 - 20], { animate: false }); // -20: ghim nằm phía trên tọa độ
  els.mapCard.querySelector(".map-card-close").focus({ preventScroll: true });
}

function hideMapCard() {
  if (els.mapCard.hidden) return;
  els.mapCard.hidden = true;
  els.mapCard.innerHTML = "";
  cardChurchId = null;
  state.church = null;
  map.setActive(null);
}

els.mapCard.addEventListener("click", (e) => {
  if (e.target.closest(".map-card-close")) hideMapCard();
});

setView(storageGet(sessionStorage, VIEW_KEY) === "map" ? "map" : "list");

// ---------- Trạng thái ----------

function setStatus(kind, title, ...notes) {
  els.status.className = `status${kind ? ` is-${kind}` : ""}`;
  els.status.innerHTML =
    `<p class="status-title">${esc(title)}</p>` + notes.filter(Boolean).map((n) => `<p class="note">${esc(n)}</p>`).join("");
  replay(els.status, "is-entering");
}

const HOW_TO = "Bấm “Tìm nhà thờ gần tôi” để dùng vị trí hiện tại, hoặc “Ghim vị trí” để chọn một điểm trên bản đồ.";

async function showIntro() {
  setStatus("", `Tìm nhà thờ trong bán kính ${radiusText()}`, HOW_TO);
  try {
    await fetchHealth();
  } catch {
    setStatus("error", "Không kết nối được máy chủ.", "Kiểm tra kết nối rồi tải lại trang.");
  }
}

// ---------- Danh sách kết quả ----------

const FLAG_ICON = `<svg class="ci-flag" viewBox="0 0 16 16" aria-label="Đã lưu" role="img"><path d="M3 1.5h1.5v13H3z"/><path d="M4.5 2h8.2l-2 3.2 2 3.3H4.5z"/></svg>`;

let lastChurches = [];

function renderList(churches, { animate = false } = {}) {
  lastChurches = churches;
  els.list.classList.toggle("is-entering", animate && !reducedMotion());
  els.list.innerHTML = churches
    .map(
      (c, i) => `
      <li style="--i:${Math.min(i, 12)}">
        <button class="church-item fx-ripple" type="button" data-id="${c.id}" data-slug="${esc(c.slug)}">
          <span class="ci-name">${esc(c.name)}${isSaved(c.church_id) ? FLAG_ICON : ""}</span>
          <span class="ci-dist">${formatDistance(c.distance_km)}</span>
          ${c.address ? `<span class="ci-addr">${esc(c.address)}</span>` : ""}
          ${c.next_mass ? `<span class="ci-next">${nextMassHtml(c.next_mass)}</span>` : ""}
        </button>
      </li>`,
    )
    .join("");
}

function highlightListItem(id) {
  for (const btn of els.list.querySelectorAll(".church-item")) {
    const active = Number(btn.dataset.id) === id;
    btn.classList.toggle("is-active", active);
    if (active) btn.scrollIntoView({ block: "nearest", behavior: reducedMotion() ? "auto" : "smooth" });
  }
}

els.list.addEventListener("click", (e) => {
  const btn = e.target.closest(".church-item");
  if (!btn) return;
  // Điện thoại: mở thẳng trang nhà thờ (chữ to, đủ giờ lễ) thay vì popup nhỏ trên bản đồ.
  if (isPhone()) location.href = churchUrl(btn.dataset.slug);
  else map.openChurch(Number(btn.dataset.id));
});

// ---------- Tab Kết quả | Đã lưu ----------

function selectTab(index, { focus = false } = {}) {
  els.tabs.forEach((tab, i) => {
    const on = i === index;
    tab.setAttribute("aria-selected", String(on));
    tab.tabIndex = on ? 0 : -1;
    els.panels[i].hidden = !on;
    if (on && focus) tab.focus();
  });
  els.tablist.style.setProperty("--tab-index", index);
  if (index === 1) renderSaved({ animate: true });
}

els.tabs.forEach((tab, i) => tab.addEventListener("click", () => selectTab(i)));
els.tablist.addEventListener("keydown", (e) => {
  const current = els.tabs.findIndex((t) => t.getAttribute("aria-selected") === "true");
  const moves = { ArrowRight: 1, ArrowLeft: -1, Home: -current, End: els.tabs.length - 1 - current };
  if (!(e.key in moves)) return;
  e.preventDefault();
  selectTab((current + moves[e.key] + els.tabs.length) % els.tabs.length, { focus: true });
});

function renderSaved({ animate = false } = {}) {
  const items = listSaved();
  els.savedCount.textContent = `(${items.length})`;
  if (!items.length) {
    els.savedList.innerHTML = `<li class="saved-empty">Chưa lưu nhà thờ nào. Mở trang một nhà thờ và bấm Lưu để thêm vào đây.</li>`;
    return;
  }
  els.savedList.classList.toggle("is-entering", animate && !reducedMotion());
  els.savedList.innerHTML = items
    .map(
      (s, i) => `
      <li class="saved-item" style="--i:${Math.min(i, 12)}" data-church-id="${esc(s.church_id)}">
        <a class="saved-link fx-ripple" href="${esc(churchUrl(s.slug))}" data-church-id="${esc(s.church_id)}">
          ${FLAG_ICON}<span>${esc(s.name)}</span>
        </a>
        <button class="icon-btn saved-remove fx-ripple" type="button" data-church-id="${esc(s.church_id)}"
                aria-label="Bỏ lưu ${esc(s.name)}" title="Bỏ lưu">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.4 5 5 6.4 10.6 12 5 17.6 6.4 19l5.6-5.6 5.6 5.6 1.4-1.4-5.6-5.6L19 6.4 17.6 5 12 10.6z"/></svg>
        </button>
      </li>`,
    )
    .join("");
}

els.savedList.addEventListener("click", (e) => {
  const btn = e.target.closest(".saved-remove");
  if (!btn) return;
  const row = btn.closest(".saved-item");
  const id = btn.dataset.churchId;
  const done = () => {
    removeSaved(id);
    toast("Đã bỏ lưu");
    els.savedList.querySelector("button, a")?.focus();
  };
  if (reducedMotion()) return done();
  row.classList.add("is-leaving");
  row.addEventListener("animationend", done, { once: true });
});

onSavedChange(() => {
  renderSaved();
  map.refreshSaved();
  renderList(lastChurches);
});
renderSaved();

// ---------- Tìm quanh một vị trí ----------

let refreshTimer = null;

function upcomingNote(churches) {
  const n = churches.filter((c) => c.next_mass).length;
  return n ? `${n} nhà thờ có lễ trong 2 giờ tới (ghim đỏ).` : "Không có nhà thờ nào có lễ trong 2 giờ tới.";
}

// Lấy lại dữ liệu im lặng, không đổi khung nhìn, giữ popup đang mở, không chạy lại hiệu ứng.
async function refresh() {
  if (!state.location || document.hidden) return;
  try {
    const data = await fetchNearby(state.location.lat, state.location.lon, radiusKm);
    map.showChurches(data.churches, { keepOpen: true });
    renderList(data.churches);
    const open = cardChurchId != null && data.churches.find((c) => c.id === cardChurchId);
    if (open) showMapCard(open, { pan: false });
    const note = els.status.querySelector(".upcoming-note");
    if (note) note.textContent = upcomingNote(data.churches);
  } catch {
    // Lần sau thử lại; dữ liệu cũ vẫn đang hiển thị.
  }
}

async function searchAround(lat, lon, { label, accuracyM, warning, pinned = false } = {}) {
  clearInterval(refreshTimer);
  state.location = { lat, lon, label, accuracyM, warning, pinned };
  announceContext();
  storageSet(sessionStorage, LAST_LOCATION_KEY, JSON.stringify({ lat, lon, label, pinned, radiusKm }));
  map.showUser(lat, lon, { radiusKm, accuracyM, label, pinned });
  map.showChurches([]);
  hideMapCard();
  els.list.innerHTML = "";
  selectTab(0);
  setStatus("loading", "Đang tìm nhà thờ…");
  try {
    const data = await fetchNearby(lat, lon, radiusKm);
    map.showChurches(data.churches, { animate: true });
    renderList(data.churches, { animate: true });
    const where = label ? `quanh ${label.toLowerCase()}` : "quanh vị trí của bạn";
    if (data.count === 0) {
      setStatus(
        "warn",
        `Không có nhà thờ nào trong bán kính ${radiusText()}.`,
        radiusKm < Math.max(...RADIUS_CHOICES_KM) ? "Chọn bán kính lớn hơn ở phía trên để tìm rộng hơn." : null,
        "Dữ liệu hiện có nhà thờ của Sài Gòn và 11 giáo phận từ Nha Trang tới Cà Mau. Bấm “Ghim vị trí” để chọn một điểm khác.",
        warning,
      );
    } else {
      setStatus(warning ? "warn" : "", `Có ${data.count} nhà thờ trong bán kính ${radiusText()}`,
        `Tìm ${where}. Bấm vào ghim hoặc tên nhà thờ để xem giờ lễ.`, warning);
      els.status.querySelector(".note")?.classList.add("hint"); // điện thoại ẩn dòng hướng dẫn cho gọn
      const note = document.createElement("p");
      note.className = "note upcoming-note";
      note.textContent = upcomingNote(data.churches);
      els.status.append(note);
      refreshTimer = setInterval(refresh, REFRESH_MS);
    }
  } catch (err) {
    setStatus("error", "Không tải được danh sách nhà thờ.", err.message);
  }
}

// ---------- Định vị bằng trình duyệt (chỉ khi người dùng bấm nút) ----------

const GEO_ERRORS = {
  1: "Bạn đã từ chối quyền truy cập vị trí. Bấm “Ghim vị trí” để chọn vị trí trên bản đồ, hoặc cho phép lại quyền vị trí trong cài đặt trình duyệt.",
  2: "Không xác định được vị trí của bạn. Bấm “Ghim vị trí” để chọn vị trí trên bản đồ.",
  3: "Lấy vị trí quá lâu. Thử lại, hoặc bấm “Ghim vị trí” để chọn vị trí trên bản đồ.",
};

function locate() {
  exitPinMode();
  if (!("geolocation" in navigator) || !window.isSecureContext) {
    setStatus("error", "Trình duyệt không hỗ trợ định vị trên trang này.", "Bấm “Ghim vị trí” để chọn vị trí trên bản đồ.");
    replay(els.pinBtn, "is-nudged");
    return;
  }
  els.locateBtn.disabled = true;
  els.locateBtn.classList.add("is-busy");
  setStatus("loading", "Đang lấy vị trí của bạn…", "Trình duyệt có thể hỏi bạn cho phép truy cập vị trí.");
  const done = () => {
    els.locateBtn.disabled = false;
    els.locateBtn.classList.remove("is-busy");
  };
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      done();
      const { latitude, longitude, accuracy } = pos.coords;
      const warning =
        accuracy > POOR_ACCURACY_M
          ? `Vị trí có thể lệch khoảng ${formatDistance(accuracy / 1000)}. Nếu chưa đúng, bấm “Ghim vị trí” để chỉnh.`
          : null;
      searchAround(latitude, longitude, { accuracyM: accuracy, warning });
    },
    (err) => {
      done();
      setStatus("error", "Chưa lấy được vị trí", GEO_ERRORS[err.code] || GEO_ERRORS[2]);
      replay(els.pinBtn, "is-nudged");
    },
    GEO_OPTIONS,
  );
}

els.locateBtn.addEventListener("click", locate);

// ---------- Ghim vị trí: ghim cố định giữa bản đồ, người dùng kéo bản đồ ----------

const lmap = map.leaflet;
let pinMode = false;

function liftPin() {
  els.pinOverlay.classList.add("is-lifted");
}
function dropPin() {
  els.pinOverlay.classList.remove("is-lifted");
}

function enterPinMode() {
  if (pinMode) return;
  pinMode = true;
  setView("map");
  lmap.closePopup();
  const start = state.location ? [state.location.lat, state.location.lon] : lmap.getCenter();
  lmap.setView(start, Math.max(lmap.getZoom(), PIN_MIN_ZOOM), { animate: !reducedMotion() });
  els.pinOverlay.hidden = false;
  els.pinBar.hidden = false;
  document.body.classList.add("is-pinning");
  els.pinBtn.setAttribute("aria-pressed", "true");
  lmap.on("movestart", liftPin);
  lmap.on("moveend", dropPin);
  els.mapEl.focus({ preventScroll: true });
}

function exitPinMode() {
  if (!pinMode) return;
  pinMode = false;
  els.pinOverlay.hidden = true;
  els.pinBar.hidden = true;
  document.body.classList.remove("is-pinning");
  els.pinBtn.setAttribute("aria-pressed", "false");
  lmap.off("movestart", liftPin);
  lmap.off("moveend", dropPin);
}

els.pinBtn.addEventListener("click", () => (pinMode ? exitPinMode() : enterPinMode()));
els.pinCancel.addEventListener("click", () => {
  exitPinMode();
  els.pinBtn.focus();
});
els.pinConfirm.addEventListener("click", () => {
  const c = lmap.getCenter();
  exitPinMode();
  if (isPhone()) setView("list");
  searchAround(c.lat, c.lng, { label: "Vị trí đã ghim", pinned: true });
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !els.mapCard.hidden) hideMapCard();
  if (e.key === "Escape" && pinMode) {
    exitPinMode();
    els.pinBtn.focus();
  }
});

// ---------- Khởi động: quay lại từ trang chi tiết thì khôi phục vị trí và bán kính ----------

// Nhà thờ người dùng bấm trong câu trả lời của chatbot (chat.js lưu trước khi mở trang chi tiết).
const FOCUS_KEY = "focusChurch";

function focusChurch(c) {
  if (!c || !Number.isFinite(c.lat) || !Number.isFinite(c.lon)) return;
  exitPinMode();
  if (isPhone()) setView("map");
  map.invalidateSize();
  map.focusChurch(c, { url: churchUrl(c.slug), useCardFor: isPhone() ? showMapCard : null });
}

function takeFocus() {
  let c = null;
  try {
    c = JSON.parse(storageGet(sessionStorage, FOCUS_KEY) || "null");
  } catch {
    c = null;
  }
  try {
    sessionStorage.removeItem(FOCUS_KEY);
  } catch {
    // Storage bị chặn: không có gì để xóa.
  }
  return c;
}

document.addEventListener("chat:church", (e) => focusChurch(e.detail));
// Trình duyệt giữ nguyên trang khi bấm Quay lại (bfcache): ghim lại nhà thờ vừa bấm.
window.addEventListener("pageshow", (e) => e.persisted && focusChurch(takeFocus()));

async function restore() {
  const focus = takeFocus();
  await restoreLocation();
  focusChurch(focus);
}

async function restoreLocation() {
  let last = null;
  try {
    last = JSON.parse(storageGet(sessionStorage, LAST_LOCATION_KEY) || "null");
  } catch {
    last = null;
  }
  if (!last || !Number.isFinite(last.lat) || !Number.isFinite(last.lon)) return showIntro();
  if (RADIUS_CHOICES_KM.includes(last.radiusKm)) {
    radiusKm = last.radiusKm;
    state.radiusKm = radiusKm;
    showRadius();
  }
  await searchAround(last.lat, last.lon, { label: last.label, pinned: last.pinned });
}

restore();
