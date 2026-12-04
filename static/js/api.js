// Gọi API của backend. Lỗi được chuyển thành Error có message tiếng Việt để hiện thẳng cho người dùng.

// Lỗi có status (0 = mất mạng) và detail (danh sách lỗi từng ô khi server trả 422).
async function requestJson(url, fallbackMessage, init = {}) {
  let res;
  try {
    res = await fetch(url, { ...init, headers: { Accept: "application/json", ...init.headers } });
  } catch {
    throw Object.assign(new Error("Không kết nối được máy chủ. Kiểm tra kết nối rồi thử lại."), { status: 0 });
  }
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;
    const msg = typeof detail === "string" ? detail : fallbackMessage;
    throw Object.assign(new Error(msg), { status: res.status, detail });
  }
  return res.json();
}

export function getJson(url, fallbackMessage) {
  return requestJson(url, fallbackMessage);
}

export function postJson(url, body, fallbackMessage, headers = {}) {
  return requestJson(url, fallbackMessage, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify(body),
  });
}

// Thử giao diện ở thời điểm khác: mở trang với ?at=2026-11-29T16:30
const SIMULATED_AT = new URLSearchParams(location.search).get("at");

function withAt(qs = new URLSearchParams()) {
  if (SIMULATED_AT) qs.set("at", SIMULATED_AT);
  const s = qs.toString();
  return s ? `?${s}` : "";
}

export function fetchNearby(lat, lon, radiusKm) {
  const qs = new URLSearchParams({ lat, lon, radius_km: radiusKm });
  return getJson(`/api/churches/nearby${withAt(qs)}`, "Không tải được danh sách nhà thờ.");
}

export function fetchChurch(slug) {
  return getJson(`/api/churches/${encodeURIComponent(slug)}${withAt()}`, "Không tải được thông tin nhà thờ.");
}

export function fetchChurchById(churchId) {
  const qs = new URLSearchParams({ church_id: churchId });
  return getJson(`/api/churches/by-id${withAt(qs)}`, "Không tải được thông tin nhà thờ.");
}

export function fetchHealth() {
  return getJson("/api/health", "Không kết nối được máy chủ.");
}

export function fetchFormData(slug) {
  const qs = new URLSearchParams({ church: slug });
  return getJson(`/api/de-nghi/hien-tai?${qs}`, "Không tải được thông tin nhà thờ.");
}
