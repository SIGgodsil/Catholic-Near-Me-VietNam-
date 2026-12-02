// Popup gọn của một nhà thờ trên bản đồ. Địa chỉ, liên hệ, nguồn giờ lễ nằm ở trang chi tiết.
import {
  LITURGY_NOTE, churchUrl, directionsUrl, esc, formatDistance, nextMassText, parishIfDifferent, shortTime,
} from "./format.js";

const SUNDAY_MAX = 6;

function times(list, max = Infinity) {
  const shown = list.slice(0, max).map((t) => `<strong class="pp-time">${esc(shortTime(t))}</strong>`).join(" · ");
  const more = list.length - max;
  return more > 0 ? `${shown} <span class="pp-more">+ ${more} giờ khác</span>` : shown;
}

export function scheduleRows(summary = []) {
  const weekday = summary.find((g) => g.key === "weekday");
  const sunday = summary.find((g) => g.key === "sunday");
  const rows = [];
  if (weekday) rows.push(`<dt>Ngày thường</dt><dd>${times(weekday.times)}</dd>`);
  else if (summary.some((g) => g.key === "other")) rows.push(`<dt>Ngày thường</dt><dd class="pp-see">xem lịch đủ ở trang chi tiết</dd>`);
  if (sunday) rows.push(`<dt>Chúa Nhật</dt><dd>${times(sunday.times, SUNDAY_MAX)}</dd>`);
  if (!rows.length) return `<p class="pp-empty">Chưa có giờ lễ trong dữ liệu.</p>`;
  return `<dl class="pp-schedule">${rows.join("")}</dl>`;
}

// Ảnh chính diện nhà thờ ở đầu thẻ; khung 16:9 cố định để popup không đổi cao khi ảnh tải xong.
// Không ghi nguồn trên thẻ cho gọn; nguồn ảnh (giaoduong.com) ghi ở trang chi tiết.
function photoHtml(p, name) {
  if (!p?.url) return "";
  return `
      <figure class="pp-photo">
        <img src="${esc(p.url)}" alt="Mặt tiền ${esc(name)}" loading="lazy" decoding="async"
             ${p.width && p.height ? `width="${p.width}" height="${p.height}"` : ""}
             onerror="this.closest('.pp-photo').remove()">
      </figure>`;
}

export function popupHtml(c) {
  const parish = parishIfDifferent(c);
  const dist = `${parish ? "cách" : "Cách"} ${formatDistance(c.distance_km)}`;
  const sub = [parish && `Giáo xứ ${esc(parish)}`, dist].filter(Boolean).join(" · ");
  return `
    <div class="pp">${photoHtml(c.photo, c.name || c.parish_name)}
      <h3>${esc(c.name || c.parish_name)}</h3>
      <p class="pp-sub">${sub}</p>
      ${c.next_mass ? `<p class="pp-next"><span class="pp-next-dot" aria-hidden="true"></span>${esc(nextMassText(c.next_mass))}</p>` : ""}
      ${scheduleRows(c.summary)}
      <p class="pp-note">${LITURGY_NOTE}</p>
      <div class="pp-actions">
        <a class="btn btn-secondary btn-sm fx-ripple" href="${esc(directionsUrl(c.lat, c.lon))}" target="_blank" rel="noopener noreferrer">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21.7 11.3 12.7 2.3a1 1 0 0 0-1.4 0l-9 9a1 1 0 0 0 0 1.4l9 9a1 1 0 0 0 1.4 0l9-9a1 1 0 0 0 0-1.4zM14 14.5V12h-4v3H8v-4a1 1 0 0 1 1-1h5V7.5l3.5 3.5-3.5 3.5z"/></svg>
          Chỉ đường</a>
        <a class="btn btn-primary btn-sm fx-ripple pp-detail" href="${esc(churchUrl(c.slug))}" data-slug="${esc(c.slug)}">Xem chi tiết</a>
      </div>
    </div>`;
}
