// Hàm định dạng và an toàn HTML dùng chung.

const HTML_ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => HTML_ESCAPES[ch]);
}

// 0.758 -> "760 m", 1.32 -> "1,3 km"
export function formatDistance(km) {
  if (km < 1) return `${Math.max(10, Math.round((km * 1000) / 10) * 10)} m`;
  return `${km.toLocaleString("vi-VN", { maximumFractionDigits: 1 })} km`;
}

// Chỉ nhận link http(s) để dữ liệu không thể chèn "javascript:".
export function safeUrl(url) {
  try {
    const u = new URL(url);
    return u.protocol === "http:" || u.protocol === "https:" ? u.href : null;
  } catch {
    return null;
  }
}

// Chỉ nhận số đủ 10 chữ số, bắt đầu bằng 0. Ô có nhiều số (cách nhau bởi - / , ;) thì lấy số hợp lệ đầu tiên.
// Trả về chuỗi 10 chữ số, hoặc null nếu không có số nào hợp lệ.
export function validPhone(phone) {
  if (!phone) return null;
  for (const part of String(phone).split(/[-–\/,;]| hoặc /)) {
    const digits = part.replace(/\D/g, "");
    if (/^0\d{9}$/.test(digits)) return digits;
  }
  return null;
}

// Hiển thị dạng 0xxx xxx xxx cho dễ đọc.
export function formatPhone(digits) {
  return `${digits.slice(0, 4)} ${digits.slice(4, 7)} ${digits.slice(7)}`;
}

export function telHref(phone) {
  const digits = validPhone(phone);
  return digits ? `tel:${digits}` : null;
}

// Không truyền origin: Google Maps tự dùng vị trí thật của người dùng (đúng cả khi họ chỉ ghim một vị trí để xem).
// Trên điện thoại link này mở thẳng app Google Maps.
export function directionsUrl(lat, lon) {
  return `https://www.google.com/maps/dir/?api=1&destination=${lat},${lon}`;
}

// Tên nhà thờ dùng trong câu hỏi gửi chatbot. Tên trùng với nhà thờ khác thì kèm giáo phận,
// nếu không chatbot trả lời cả các nhà thờ cùng tên ở giáo phận khác.
export function churchAskName(c) {
  const short = c.name.replace(/^(nhà thờ|giáo xứ)\s+/iu, "");
  return c.name_ambiguous && c.diocese ? `${short} (${c.diocese})` : short;
}

export function churchUrl(slug) {
  return `/nha-tho/${encodeURIComponent(slug)}`;
}

// "05:30" -> "5:30" cho dễ đọc; giữ nguyên nếu không đúng dạng.
export function shortTime(t) {
  return String(t).replace(/^0(\d):/, "$1:");
}

// 45 -> "45 phút", 60 -> "1 giờ", 107 -> "1 giờ 47 phút"
function formatDuration(minutes) {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (!h) return `${m} phút`;
  return m ? `${h} giờ ${m} phút` : `${h} giờ`;
}

// "Lễ lúc 17:30, còn 45 phút" / "Lễ lúc 0:30 (ngày mai), còn 1 giờ 30 phút"
function nextMassParts(m) {
  const when = m.minutes_until === 0 ? "bắt đầu ngay bây giờ" : `còn ${formatDuration(m.minutes_until)}`;
  return [shortTime(m.time), `${m.tomorrow ? " (ngày mai)" : ""}, ${when}`];
}

export function nextMassText(m) {
  const [time, rest] = nextMassParts(m);
  return `Lễ lúc ${time}${rest}`;
}

// Như nextMassText nhưng trả HTML đã escape, giờ lễ in đậm cho dễ đọc.
export function nextMassHtml(m) {
  const [time, rest] = nextMassParts(m);
  return `Lễ lúc <strong>${esc(time)}</strong>${esc(rest)}`;
}

export const LITURGY_NOTE = "Giờ lễ có thể thay đổi theo lịch phụng vụ, nên xem lại thông báo của giáo xứ.";

// Tên giáo xứ chỉ đáng hiện khi khác tên nhà thờ ("Nhà thờ Tân Định" / "Tân Định" là một).
export function parishIfDifferent(c) {
  if (!c.parish_name) return null;
  const strip = (s) => String(s || "").toLowerCase().replace(/^(nhà thờ|giáo xứ|giáo họ)\s+/u, "").trim();
  return strip(c.parish_name) === strip(c.name) ? null : c.parish_name;
}
