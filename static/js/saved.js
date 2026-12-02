// Nhà thờ đã lưu (cờ vàng). Chỉ nằm trong localStorage của trình duyệt, không có tài khoản.
// Lưu church_id vì ổn định hơn slug; slug dùng để mở trang, nếu 404 thì tìm lại theo church_id.

const KEY = "cnm-saved-churches";
const listeners = new Set();

function read() {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => x && x.church_id && x.slug) : [];
  } catch {
    return [];
  }
}

function write(list) {
  try {
    localStorage.setItem(KEY, JSON.stringify(list));
  } catch {
    // Chế độ riêng tư chặn storage: vẫn đổi trạng thái trong lần mở này.
  }
  memory = list;
  listeners.forEach((fn) => fn(list));
}

let memory = read();

export function listSaved() {
  return [...memory].sort((a, b) => (b.saved_at || "").localeCompare(a.saved_at || ""));
}

export function isSaved(churchId) {
  return memory.some((x) => x.church_id === churchId);
}

// Trả về trạng thái mới (true = đã lưu).
export function toggleSaved({ church_id, slug, name }) {
  if (isSaved(church_id)) {
    write(memory.filter((x) => x.church_id !== church_id));
    return false;
  }
  write([...memory, { church_id, slug, name, saved_at: new Date().toISOString() }]);
  return true;
}

export function removeSaved(churchId) {
  write(memory.filter((x) => x.church_id !== churchId));
}

// Cập nhật slug/tên khi trang chi tiết tìm lại được nhà thờ theo church_id.
export function refreshSaved({ church_id, slug, name }) {
  if (!isSaved(church_id)) return;
  write(memory.map((x) => (x.church_id === church_id ? { ...x, slug, name } : x)));
}

export function onSavedChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

// Đồng bộ giữa các tab đang mở.
window.addEventListener("storage", (e) => {
  if (e.key !== KEY) return;
  memory = read();
  listeners.forEach((fn) => fn(memory));
});
