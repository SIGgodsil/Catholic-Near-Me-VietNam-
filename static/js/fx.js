// Hiệu ứng đáp lại thao tác (gợn sóng khi bấm, toast) và vài tiện ích giao diện dùng chung.
// Mọi hiệu ứng tắt khi máy bật "giảm chuyển động".

const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
export const reducedMotion = () => motionQuery.matches;

// Gợn sóng lan từ đúng điểm bấm, cho mọi phần tử có class .fx-ripple (nút, chip, mục danh sách).
// Bấm bằng bàn phím thì gợn từ giữa nút.
document.addEventListener("pointerdown", (e) => {
  const el = e.target.closest(".fx-ripple");
  if (!el || el.disabled || reducedMotion()) return;
  spawnRipple(el, e.clientX, e.clientY);
});
document.addEventListener("keydown", (e) => {
  if ((e.key === "Enter" || e.key === " ") && e.target.classList?.contains("fx-ripple") && !reducedMotion()) {
    const r = e.target.getBoundingClientRect();
    spawnRipple(e.target, r.left + r.width / 2, r.top + r.height / 2);
  }
});

function spawnRipple(el, x, y) {
  const r = el.getBoundingClientRect();
  const size = Math.hypot(Math.max(x - r.left, r.right - x), Math.max(y - r.top, r.bottom - y)) * 2;
  const dot = document.createElement("span");
  dot.className = "ripple";
  dot.style.cssText = `width:${size}px;height:${size}px;left:${x - r.left - size / 2}px;top:${y - r.top - size / 2}px`;
  el.append(dot);
  dot.addEventListener("animationend", () => dot.remove(), { once: true });
}

// Chạy lại một animation CSS trên phần tử (gỡ class, ép reflow, gắn lại).
export function replay(el, cls) {
  if (!el || reducedMotion()) return;
  el.classList.remove(cls);
  void el.offsetWidth;
  el.classList.add(cls);
  el.addEventListener("animationend", () => el.classList.remove(cls), { once: true });
}

// ---------- Toast (role=status) ----------

let toastEl = null;
let toastTimer = null;

export function toast(message) {
  if (!toastEl) {
    toastEl = document.createElement("div");
    toastEl.className = "toast";
    toastEl.setAttribute("role", "status");
    toastEl.setAttribute("aria-live", "polite");
    document.body.append(toastEl);
  }
  clearTimeout(toastTimer);
  toastEl.classList.remove("is-visible");
  void toastEl.offsetWidth;
  toastEl.textContent = message;
  toastEl.classList.add("is-visible");
  toastTimer = setTimeout(() => toastEl.classList.remove("is-visible"), 2500);
}

// ---------- Sao chép link ----------

// Trả về true nếu đã chép vào clipboard. Không dùng được clipboard thì hiện ô chữ có sẵn link đã chọn.
export async function copyLink(url, fallbackHost) {
  try {
    await navigator.clipboard.writeText(url);
    toast("Đã sao chép link");
    return true;
  } catch {
    showManualCopy(url, fallbackHost);
    return false;
  }
}

function showManualCopy(url, host) {
  let box = host.querySelector(".manual-copy");
  if (!box) {
    box = document.createElement("div");
    box.className = "manual-copy";
    box.innerHTML = `<label>Sao chép link này<input type="text" readonly></label>`;
    host.append(box);
  }
  const input = box.querySelector("input");
  input.value = url;
  input.focus();
  input.select();
}
