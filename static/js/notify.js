// Thông báo ngắn ở mép trên khi admin vừa duyệt cập nhật một nhà thờ. Không làm phiền:
// - tự ẩn sau vài giây, không âm thanh, không chặn thao tác bên dưới, mỗi lần chỉ một thông báo;
// - lần đầu vào web không hiện tin cũ, chỉ hiện tin mới từ lần xem trước (tin trong 24 giờ);
// - bấm vào để giữ lại đọc (không mở trang nào), vuốt lên để ẩn.
import { reducedMotion } from "./fx.js";

const SEEN_KEY = "cnm-notice-seen";
const POLL_MS = 60_000;
const SHOW_MS = 6_000;
const MAX_AGE_MS = 24 * 3600 * 1000;
const SWIPE_HIDE_PX = 36;

let box = null;
let hideTimer = 0;

function seenId() {
  const raw = localStorage.getItem(SEEN_KEY);
  return raw === null ? null : Number(raw) || 0;
}

async function check() {
  if (document.hidden) return;
  let items;
  try {
    const res = await fetch("/api/thong-bao");
    if (!res.ok) return;
    ({ items } = await res.json());
  } catch {
    return;
  }
  if (!items.length) return;
  const seen = seenId();
  localStorage.setItem(SEEN_KEY, String(items[0].id));
  if (seen === null) return; // lần đầu vào web: chỉ ghi mốc
  const fresh = items.filter((n) => n.id > seen && Date.now() - Date.parse(n.at) < MAX_AGE_MS);
  if (fresh.length) show(fresh);
}

function message(fresh) {
  const [n] = fresh;
  const more = fresh.length > 1 ? ` và ${fresh.length - 1} nhà thờ khác` : "";
  return `${n.what[0].toUpperCase()}${n.what.slice(1)} ${n.name}${more} vừa được cập nhật.`;
}

function show(fresh) {
  hide(true);
  box = document.createElement("div");
  box.className = "notice";
  box.setAttribute("role", "status");
  box.innerHTML = `
    <span class="notice-icon" aria-hidden="true">✓</span>
    <div class="notice-text">
      <strong>Thông tin mới</strong>
      <span></span>
      <small class="notice-hint">Vuốt lên để ẩn</small>
    </div>
    <span class="notice-timer" aria-hidden="true"></span>`;
  box.querySelector(".notice-text span").textContent = message(fresh);
  box.style.setProperty("--show-ms", `${SHOW_MS}ms`);
  document.body.append(box);
  enableSwipe(box);
  requestAnimationFrame(() => box?.classList.add("is-in"));
  hideTimer = setTimeout(hide, SHOW_MS);
}

function hide(instant = false) {
  clearTimeout(hideTimer);
  const el = box;
  box = null;
  if (!el) return;
  if (instant === true || reducedMotion()) return el.remove();
  el.classList.remove("is-in");
  el.classList.add("is-out");
  el.addEventListener("transitionend", () => el.remove(), { once: true });
  setTimeout(() => el.remove(), 600); // phòng khi transitionend không chạy
}

// Bấm (không kéo) thì giữ thông báo lại; kéo lên quá ngưỡng thì ẩn, chưa tới thì bật về chỗ cũ.
function enableSwipe(el) {
  let startY = null;
  let dy = 0;
  el.addEventListener("pointerdown", (e) => {
    startY = e.clientY;
    dy = 0;
    el.setPointerCapture(e.pointerId);
    el.classList.add("is-dragging");
  });
  el.addEventListener("pointermove", (e) => {
    if (startY === null) return;
    dy = Math.min(0, e.clientY - startY);
    el.style.setProperty("--drag", `${dy}px`);
  });
  const end = () => {
    if (startY === null) return;
    startY = null;
    el.classList.remove("is-dragging");
    if (dy < -SWIPE_HIDE_PX) return hide();
    el.style.setProperty("--drag", "0px");
    if (Math.abs(dy) < 6) pin(el);
  };
  el.addEventListener("pointerup", end);
  el.addEventListener("pointercancel", end);
}

function pin(el) {
  clearTimeout(hideTimer);
  el.classList.add("is-pinned");
}

check();
setInterval(check, POLL_MS);
document.addEventListener("visibilitychange", check);
