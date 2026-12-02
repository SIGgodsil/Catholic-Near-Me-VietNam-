// Gọi API của backend. Lỗi được chuyển thành Error có message tiếng Việt để hiện thẳng cho người dùng.

async function getJson(url, fallbackMessage) {
  let res;
  try {
    res = await fetch(url, { headers: { Accept: "application/json" } });
  } catch {
    throw Object.assign(new Error("Không kết nối được máy chủ. Kiểm tra kết nối rồi tải lại trang."), { status: 0 });
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const msg = typeof body?.detail === "string" ? body.detail : fallbackMessage;
    throw Object.assign(new Error(msg), { status: res.status });
  }
  return res.json();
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
