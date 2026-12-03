// Trang thông tin một nhà thờ: /nha-tho/<slug>.
import { fetchChurch, fetchChurchById } from "./api.js";
import {
  LITURGY_NOTE, churchUrl, directionsUrl, esc, formatDistance, nextMassHtml, parishIfDifferent, safeUrl, shortTime,
  formatPhone, telHref, validPhone,
} from "./format.js";
import { copyLink, reducedMotion, replay, toast } from "./fx.js";
import { isSaved, listSaved, onSavedChange, refreshSaved, toggleSaved } from "./saved.js";
import { state } from "./state.js";

const root = document.getElementById("church");
const slug = decodeURIComponent(location.pathname.replace(/^\/nha-tho\//, "").replace(/\/$/, ""));
const REQUEST_URL = "/de-nghi-cap-nhat";

// ---------- Hình minh họa khi chưa có ảnh: mặt tiền nhà thờ nét mảnh ----------

const FACADE_SVG = `
  <svg class="facade" viewBox="0 0 320 180" aria-hidden="true">
    <g class="facade-lines">
      <path d="M40 172h240"/>
      <path class="facade-tower" d="M78 172V80h28v92M74 80h36M78 80l14-42 14 42M92 38V24m-5 5h10"/>
      <path class="facade-tower" d="M214 172V80h28v92M210 80h36M214 80l14-42 14 42M228 38V24m-5 5h10"/>
      <path d="M106 172V96l54-48 54 48v76"/>
      <path class="facade-cross" d="M160 48V18m-9 9h18"/>
      <circle cx="160" cy="92" r="15"/><circle cx="160" cy="92" r="6"/>
      <path d="M145 92h30M160 77v30"/>
      <path class="facade-door" d="M146 172v-34a14 14 0 0 1 28 0v34"/>
      <path d="M120 172v-28a7 7 0 0 1 14 0v28M186 172v-28a7 7 0 0 1 14 0v28"/>
      <path d="M88 112v-8a4 4 0 0 1 8 0v8zM224 112v-8a4 4 0 0 1 8 0v8zM88 142v-8a4 4 0 0 1 8 0v8zM224 142v-8a4 4 0 0 1 8 0v8z"/>
    </g>
  </svg>`;

const ICONS = {
  directions: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21.7 11.3 12.7 2.3a1 1 0 0 0-1.4 0l-9 9a1 1 0 0 0 0 1.4l9 9a1 1 0 0 0 1.4 0l9-9a1 1 0 0 0 0-1.4zM14 14.5V12h-4v3H8v-4a1 1 0 0 1 1-1h5V7.5l3.5 3.5-3.5 3.5z"/></svg>`,
  flag: `<svg class="flag-icon" viewBox="0 0 24 24" aria-hidden="true"><path class="flag-pole" d="M5 2h2v20H5z"/><path class="flag-cloth" d="M7.5 3.5h11.2l-2.8 4.5 2.8 4.5H7.5z"/></svg>`,
  link: `<svg class="copy-icon" viewBox="0 0 24 24" aria-hidden="true"><path class="copy-link" d="M10.6 13.4a1 1 0 0 1 0-1.4l3.4-3.4a1 1 0 1 1 1.4 1.4L12 13.4a1 1 0 0 1-1.4 0zM8.5 19a4.5 4.5 0 0 1-3.2-7.7l2.1-2.1 1.4 1.4-2.1 2.1a2.5 2.5 0 0 0 3.5 3.5l2.1-2.1 1.4 1.4-2.1 2.1A4.5 4.5 0 0 1 8.5 19zm8.1-4.8-1.4-1.4 2.1-2.1a2.5 2.5 0 1 0-3.5-3.5l-2.1 2.1-1.4-1.4 2.1-2.1a4.5 4.5 0 0 1 6.4 6.4z"/><path class="copy-check" d="M5 12.5l4.5 4.5L19 7.5"/></svg>`,
  chevron: `<svg class="chev" viewBox="0 0 24 24" aria-hidden="true"><path d="M8.6 5.4 10 4l8 8-8 8-1.4-1.4 6.6-6.6z"/></svg>`,
  edit: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 17.2V21h3.8L17.8 9.9l-3.7-3.7zM20.7 7a1 1 0 0 0 0-1.4l-2.3-2.3a1 1 0 0 0-1.4 0l-1.8 1.8 3.7 3.7z"/></svg>`,
  phone: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.25 11.4 11.4 0 0 0 3.6.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.57a1 1 0 0 1-.25 1z"/></svg>`,
  zoom: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 3a7 7 0 0 1 5.6 11.2l5.1 5.1-1.4 1.4-5.1-5.1A7 7 0 1 1 10 3zm0 2a5 5 0 1 0 0 10 5 5 0 0 0 0-10zm-1 2h2v2h2v2h-2v2H9v-2H7V9h2z"/></svg>`,
  prev: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15.4 5.4 14 4l-8 8 8 8 1.4-1.4L8.8 12z"/></svg>`,
  next: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8.6 5.4 10 4l8 8-8 8-1.4-1.4 6.6-6.6z"/></svg>`,
  close: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.4 5 12 10.6 17.6 5 19 6.4 13.4 12l5.6 5.6-1.4 1.4-5.6-5.6L6.4 19 5 17.6l5.6-5.6L5 6.4z"/></svg>`,
  chat: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H8l-4 4V6a2 2 0 0 1 2-2z"/></svg>`,
};

// ---------- Tiện ích ----------

function haversineKm(a, b) {
  const rad = (d) => (d * Math.PI) / 180;
  const dLat = rad(b.lat - a.lat);
  const dLon = rad(b.lon - a.lon);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLon / 2) ** 2;
  return 2 * 6371.0088 * Math.asin(Math.min(1, Math.sqrt(h)));
}

function lastLocation() {
  try {
    const v = JSON.parse(sessionStorage.getItem("lastLocation") || "null");
    return v && Number.isFinite(v.lat) && Number.isFinite(v.lon) ? v : null;
  } catch {
    return null;
  }
}

const requestHref = (muc) => `${REQUEST_URL}?${new URLSearchParams({ church: slug, muc })}`;
const timeChips = (times) => times.map((t) => `<span class="time">${esc(shortTime(t))}</span>`).join("");

function nextMassBanner(c) {
  if (!c.next_mass) return "";
  return `<p class="next-banner"><span class="pp-next-dot" aria-hidden="true"></span><span>${nextMassHtml(c.next_mass)}</span></p>`;
}

// ---------- Các mục ----------

function heroHtml(c) {
  const parish = parishIfDifferent(c);
  const line2 = [parish && `Giáo xứ ${parish}`, c.diocese].filter(Boolean).join(", ");
  const from = lastLocation();
  const dist = from && c.lat != null ? `Cách bạn ${formatDistance(haversineKm(from, c))}` : null;
  const saved = isSaved(c.church_id);
  const tel = telHref(c.phone);
  const photos = c.photos || [];
  const thumbs = photos.length > 1
    ? `<div class="thumbs" role="group" aria-label="Chọn ảnh">${photos
        .map((p, i) => `<button type="button" class="thumb fx-ripple" data-i="${i}" aria-label="Xem ảnh ${i + 1}" aria-pressed="${i === 0}">
            <img src="${esc(p.url)}" alt="" loading="lazy"></button>`)
        .join("")}</div>`
    : "";
  return `
    <section class="hero" aria-labelledby="church-name">
      <figure class="cover ${photos.length ? "" : "is-empty"}">
        <div class="cover-frame">
          ${photos.length
            ? `<img class="cover-img" src="${esc(photos[0].url)}" alt="Nhà thờ ${esc(c.name)}" loading="eager"
                 ${photos[0].width && photos[0].height ? `width="${photos[0].width}" height="${photos[0].height}"` : ""}>`
            : ""}
          <div class="cover-fallback">${FACADE_SVG}<span class="cover-empty-text">Chưa có ảnh nhà thờ này</span></div>
          ${photos.length ? `<button type="button" class="zoom-btn fx-ripple" aria-label="Phóng to ảnh">${ICONS.zoom}<span>Phóng to</span></button>` : ""}
          <span class="credit"></span>
        </div>
        ${thumbs ? `<figcaption class="cover-meta">${thumbs}</figcaption>` : ""}
      </figure>
      <h1 id="church-name">${esc(c.name)}</h1>
      ${line2 ? `<p class="hero-sub">${esc(line2)}</p>` : ""}
      <p class="hero-addr">${[c.address && esc(c.address), dist && `<span class="hero-dist">${esc(dist)}</span>`].filter(Boolean).join(" · ")}</p>
      <div class="hero-actions">
        ${c.lat != null ? `<a class="btn btn-primary fx-ripple ${tel ? "" : "btn-wide"}" href="${esc(directionsUrl(c.lat, c.lon))}" target="_blank" rel="noopener noreferrer">${ICONS.directions}Chỉ đường</a>` : ""}
        ${tel ? `<a class="btn btn-secondary btn-call fx-ripple" href="${esc(tel)}">${ICONS.phone}Gọi điện</a>` : ""}
        <button id="save-btn" class="btn btn-secondary btn-save fx-ripple" type="button" aria-pressed="${saved}">
          ${ICONS.flag}<span class="save-label">${saved ? "Đã lưu" : "Lưu"}</span>
          <span class="burst" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></span>
        </button>
        <button id="copy-btn" class="btn btn-secondary btn-copy fx-ripple" type="button">${ICONS.link}<span>Sao chép link</span></button>
      </div>
    </section>`;
}

function massHtml(c) {
  const rows = (c.summary || [])
    .map((g) => `<div class="sched-row"><dt>${esc(g.label)}</dt><dd>${timeChips(g.times)}</dd></div>`)
    .join("");
  const src = safeUrl(c.mass_url);
  return `
    <section class="block" aria-labelledby="h-mass">
      <h2 id="h-mass">Giờ Thánh lễ</h2>
      ${nextMassBanner(c)}
      ${rows ? `<dl class="sched">${rows}</dl>` : `<p class="empty">Chưa có giờ lễ trong dữ liệu.</p>`}
      ${c.mass_note ? `<p class="mass-note">${esc(c.mass_note)}</p>` : ""}
      ${src ? `<p class="source"><a class="text-link" href="${esc(src)}" target="_blank" rel="noopener noreferrer">Nguồn giờ lễ</a></p>` : ""}
      <p class="note">${LITURGY_NOTE}</p>
      ${c.updated_at ? `<p class="note">Cập nhật ngày ${esc(new Date(c.updated_at).toLocaleDateString("vi-VN"))}, theo đề nghị của người dùng, đã được kiểm duyệt.</p>` : ""}
      <a class="btn btn-secondary btn-sm fx-ripple block-action" href="${esc(requestHref("gio-le"))}">${ICONS.edit}Đề nghị cập nhật giờ lễ</a>
    </section>`;
}

function sacramentsHtml(c) {
  // Sau này API trả thêm confession/adoration thì tự hiện ra.
  const val = (v) => (v ? esc(v) : `<span class="empty">Chưa có thông tin</span>`);
  return `
    <section class="block" aria-labelledby="h-sac">
      <h2 id="h-sac">Giờ giải tội &amp; chầu Thánh Thể</h2>
      <dl class="info">
        <div class="info-row"><dt>Giờ giải tội</dt><dd>${val(c.confession)}</dd></div>
        <div class="info-row"><dt>Chầu Thánh Thể</dt><dd>${val(c.adoration)}</dd></div>
      </dl>
      <p class="note">Thông tin chưa đúng hoặc còn thiếu? Gửi đề nghị cập nhật, không cần tài khoản.</p>
      <a class="btn btn-secondary btn-sm fx-ripple block-action" href="${esc(requestHref("giai-toi"))}">${ICONS.edit}Đề nghị cập nhật</a>
    </section>`;
}

function infoHtml(c) {
  const tel = telHref(c.phone);
  const web = safeUrl(c.website);
  const parishUrl = safeUrl(c.parish_url);
  const host = (u) => new URL(u).hostname.replace(/^www\./, "");
  const rows = [
    ["Bổn mạng", c.patron && esc(c.patron)],
    ["Năm thành lập", c.founded && esc(c.founded)],
    ["Giáo hạt", c.deanery && esc(c.deanery)],
    ["Giáo phận", c.diocese && esc(c.diocese)],
    ["Điện thoại", tel && `<a class="text-link" href="${esc(tel)}">${esc(formatPhone(validPhone(c.phone)))}</a>`],
    ["Email", c.email && `<a class="text-link" href="mailto:${esc(c.email)}">${esc(c.email)}</a>`],
    ["Website", web && `<a class="text-link" href="${esc(web)}" target="_blank" rel="noopener noreferrer">${esc(host(web))}</a>`],
    ["Trang giáo xứ", parishUrl && `<a class="text-link" href="${esc(parishUrl)}" target="_blank" rel="noopener noreferrer">${esc(host(parishUrl))}</a>`],
  ].filter(([, v]) => v);
  const history = c.history
    ? c.history.split(/\n{2,}/).map((p) => `<p>${esc(p)}</p>`).join("")
    : `<p class="empty">Chưa có thông tin lược sử.
         <a class="text-link" href="${esc(requestHref("luoc-su"))}">Đề xuất bổ sung</a></p>`;
  return `
    <section class="block" aria-labelledby="h-info">
      <h2 id="h-info">Lược sử &amp; thông tin giáo xứ</h2>
      ${rows.length ? `<dl class="info">${rows.map(([k, v]) => `<div class="info-row"><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl>` : ""}
      <h3 class="sub-h">Lược sử</h3>
      <div class="history">${history}</div>
    </section>`;
}

// Mẫu câu đã thử với chatbot thật (xem commit). Tên trùng với nhà thờ khác thì kèm giáo phận,
// nếu không chatbot trả lời cả các nhà thờ cùng tên ở giáo phận khác.
function faqQuestions(c) {
  const short = c.name.replace(/^(nhà thờ|giáo xứ)\s+/iu, "");
  const name = c.name_ambiguous && c.diocese ? `${short} (${c.diocese})` : short;
  return [
    `Chúa Nhật nhà thờ ${name} có lễ mấy giờ?`,
    `Hôm nay nhà thờ ${name} còn lễ nào không?`,
    `Tối ngày thường nhà thờ ${name} có lễ lúc mấy giờ?`,
    `Thứ Bảy nhà thờ ${name} có lễ chiều không?`,
  ];
}

function faqHtml(c) {
  return `
    <section class="block" aria-labelledby="h-faq">
      <h2 id="h-faq">Câu hỏi thường gặp</h2>
      <p class="note">Bấm một câu để hỏi trợ lý giờ lễ.</p>
      <div class="faq">${faqQuestions(c)
        .map((q) => `<button type="button" class="faq-chip fx-ripple">${ICONS.chat}<span>${esc(q)}</span></button>`)
        .join("")}</div>
    </section>`;
}

function nearbyHtml(c) {
  const items = (c.nearby || [])
    .map(
      (n, i) => `
      <li style="--i:${i}">
        <a class="near fx-ripple" href="${esc(churchUrl(n.slug))}">
          <span class="near-name">${esc(n.name)}</span>
          <span class="near-dist">${formatDistance(n.distance_km)}</span>
          ${n.next_mass ? `<span class="near-next">${nextMassHtml(n.next_mass)}</span>` : ""}
          ${ICONS.chevron}
        </a>
      </li>`,
    )
    .join("");
  return `
    <section class="block" aria-labelledby="h-near">
      <h2 id="h-near">Nhà thờ lân cận</h2>
      ${items ? `<ul class="nearby">${items}</ul>` : `<p class="empty">Không có nhà thờ nào khác trong bán kính 5 km.</p>`}
    </section>`;
}

const ETIQUETTE = [
  "Mặc gọn gàng, kín đáo một chút: áo có tay, quần hoặc váy dài qua gối là vừa đẹp.",
  "Đến sớm khoảng 10–15 phút để kịp gửi xe và tìm chỗ ngồi.",
  "Nhớ chuyển điện thoại sang chế độ im lặng nhé.",
  "Trong nhà thờ, mọi người thường nói nhỏ và không ăn uống hay hút thuốc.",
  "Muốn chụp ảnh? Bạn có thể chụp trước hoặc sau thánh lễ, nhớ tắt đèn flash; trong giờ lễ thì nên cất máy. Một số giáo xứ không cho chụp, nếu chưa chắc hãy hỏi ban quản lý giáo xứ.",
  "Đến lúc rước lễ, nếu bạn không phải người Công giáo, bạn có thể ngồi tại chỗ, hoặc lên khoanh tay trước ngực để linh mục ban phép lành (tùy nơi).",
  "Nếu bạn là người Công giáo: nhớ giữ chay một giờ trước khi rước lễ.",
  "Gửi xe đúng chỗ để cổng và lối đi luôn thông thoáng.",
  "Đi cùng bé nhỏ? Không sao cả. Nếu bé quấy, bạn có thể bế bé ra phía sau một lát.",
];

function etiquetteHtml() {
  return `
    <section class="block block--quiet" aria-labelledby="h-etiq">
      <h2 id="h-etiq">Khi đến nhà thờ</h2>
      <p>Lần đầu đến nhà thờ? Vài điều nhỏ dưới đây giúp bạn thấy thoải mái và cùng mọi người giữ không khí trang nghiêm.</p>
      <ul class="etiquette">${ETIQUETTE.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>
      <p class="closing">Nhà thờ luôn chào đón mọi người, kể cả khi bạn không theo đạo.</p>
    </section>`;
}

// ---------- Hiển thị ----------

function render(c) {
  document.title = `${c.name} – Giờ lễ | Catholic Near Me`;
  root.innerHTML = `
    ${heroHtml(c)}
    <div class="blocks">
      ${massHtml(c)}
      ${sacramentsHtml(c)}
      ${infoHtml(c)}
      ${faqHtml(c)}
      ${nearbyHtml(c)}
      ${etiquetteHtml()}
    </div>`;
  root.setAttribute("aria-busy", "false");
  root.classList.add("is-loaded");
  wirePhotos(c);
  wireActions(c);
  // Trợ lý dùng vị trí nhà thờ này làm ngữ cảnh cho câu hỏi "gần đây".
  if (c.lat != null) state.location = { lat: c.lat, lon: c.lon, label: c.name, chatLabel: "Đang hỏi quanh" };
}

function wirePhotos(c) {
  const photos = c.photos || [];
  const figure = root.querySelector(".cover");
  const img = root.querySelector(".cover-img");
  const credit = root.querySelector(".credit");
  const showCredit = (p) => {
    if (!p?.credit) return (credit.innerHTML = "");
    const page = safeUrl(p.page_url);
    credit.innerHTML = page
      ? `Ảnh: <a class="text-link" href="${esc(page)}" target="_blank" rel="noopener noreferrer">${esc(p.credit)}</a>`
      : `Ảnh: ${esc(p.credit)}`;
  };
  if (!img) return;
  showCredit(photos[0]);
  img.addEventListener("load", () => figure.classList.add("is-ready"));
  if (img.complete && img.naturalWidth) figure.classList.add("is-ready");
  // Ảnh lỗi: quay về hình minh họa, không ghi nguồn.
  img.addEventListener("error", () => {
    figure.classList.add("is-empty");
    figure.classList.remove("is-ready");
    credit.innerHTML = "";
  });
  let current = 0;
  // Bấm ảnh bìa hoặc nút "Phóng to": xem ảnh lớn, đi tiếp bằng nút trái/phải.
  const zoom = () => openLightbox(photos, current, c.name);
  root.querySelector(".zoom-btn")?.addEventListener("click", zoom);
  img.addEventListener("click", zoom);
  root.querySelector(".thumbs")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".thumb");
    if (!btn) return;
    current = Number(btn.dataset.i);
    const p = photos[current];
    root.querySelectorAll(".thumb").forEach((t) => t.setAttribute("aria-pressed", String(t === btn)));
    const swap = () => {
      figure.classList.remove("is-empty");
      img.src = p.url;
      showCredit(p);
    };
    if (reducedMotion()) return swap();
    img.classList.add("is-fading");
    setTimeout(() => {
      swap();
      img.classList.remove("is-fading");
    }, 200);
  });
}

// ---------- Xem ảnh phóng to ----------

function openLightbox(photos, start, name) {
  if (!photos.length) return;
  const many = photos.length > 1;
  const dlg = document.createElement("dialog");
  dlg.className = "lightbox";
  dlg.setAttribute("aria-label", `Ảnh nhà thờ ${name}`);
  dlg.innerHTML = `
    <div class="lb-top">
      <span class="lb-count" aria-live="polite"></span>
      <button type="button" class="lb-btn lb-close fx-ripple">${ICONS.close}<span>Đóng</span></button>
    </div>
    <figure class="lb-stage">
      <img class="lb-img" alt="">
      <figcaption class="lb-credit"></figcaption>
    </figure>
    ${many ? `<div class="lb-nav">
      <button type="button" class="lb-btn lb-prev fx-ripple">${ICONS.prev}<span>Ảnh trước</span></button>
      <button type="button" class="lb-btn lb-next fx-ripple"><span>Ảnh sau</span>${ICONS.next}</button>
    </div>` : ""}`;
  document.body.append(dlg);
  const imgEl = dlg.querySelector(".lb-img");
  let i = start;
  const show = () => {
    const p = photos[i];
    imgEl.src = p.url;
    imgEl.alt = `Nhà thờ ${name}, ảnh ${i + 1}`;
    dlg.querySelector(".lb-count").textContent = many ? `Ảnh ${i + 1} / ${photos.length}` : "";
    dlg.querySelector(".lb-credit").textContent = p.credit ? `Ảnh: ${p.credit}` : "";
  };
  const go = (d) => {
    i = (i + d + photos.length) % photos.length;
    show();
  };
  dlg.querySelector(".lb-close").addEventListener("click", () => dlg.close());
  dlg.querySelector(".lb-prev")?.addEventListener("click", () => go(-1));
  dlg.querySelector(".lb-next")?.addEventListener("click", () => go(1));
  // Bấm vào nền tối (ngoài ảnh và nút) cũng đóng.
  dlg.addEventListener("click", (e) => {
    if (e.target === dlg || e.target.classList.contains("lb-stage")) dlg.close();
  });
  dlg.addEventListener("keydown", (e) => {
    if (!many) return;
    if (e.key === "ArrowLeft") go(-1);
    else if (e.key === "ArrowRight") go(1);
  });
  dlg.addEventListener("close", () => {
    document.body.classList.remove("lb-open");
    dlg.remove();
  });
  show();
  document.body.classList.add("lb-open");
  dlg.showModal();
  dlg.querySelector(many ? ".lb-next" : ".lb-close").focus();
}

function wireActions(c) {
  const saveBtn = document.getElementById("save-btn");
  const syncSave = () => {
    const saved = isSaved(c.church_id);
    saveBtn.setAttribute("aria-pressed", String(saved));
    saveBtn.querySelector(".save-label").textContent = saved ? "Đã lưu" : "Lưu";
  };
  saveBtn.addEventListener("click", () => {
    const saved = toggleSaved(c);
    syncSave();
    replay(saveBtn, saved ? "is-popping" : "is-unpopping");
    toast(saved ? "Đã lưu nhà thờ" : "Đã bỏ lưu");
  });
  onSavedChange(syncSave);

  const copyBtn = document.getElementById("copy-btn");
  copyBtn.addEventListener("click", async () => {
    const ok = await copyLink(location.origin + churchUrl(c.slug), copyBtn.closest(".hero"));
    if (!ok) return;
    copyBtn.classList.add("is-copied");
    copyBtn.querySelector("span").textContent = "Đã sao chép";
    setTimeout(() => {
      copyBtn.classList.remove("is-copied");
      copyBtn.querySelector("span").textContent = "Sao chép link";
    }, 1800);
  });

  root.querySelector(".faq").addEventListener("click", (e) => {
    const chip = e.target.closest(".faq-chip");
    if (!chip) return;
    document.dispatchEvent(new CustomEvent("chat:ask", { detail: { question: chip.textContent.trim() } }));
  });
}

function renderError(title, message, { notFound = false } = {}) {
  document.title = `${notFound ? "Không tìm thấy nhà thờ" : "Lỗi"} | Catholic Near Me`;
  root.setAttribute("aria-busy", "false");
  root.innerHTML = `
    <section class="error-state">
      <div class="error-art">${FACADE_SVG}</div>
      <h1>${esc(title)}</h1>
      <p>${esc(message)}</p>
      <div class="hero-actions">
        <a class="btn btn-primary fx-ripple" href="/">Về bản đồ</a>
        ${notFound ? "" : `<button class="btn btn-secondary fx-ripple" type="button" onclick="location.reload()">Tải lại trang</button>`}
      </div>
    </section>`;
}

// ---------- Tải dữ liệu ----------

async function load() {
  try {
    render(await fetchChurch(slug));
  } catch (err) {
    if (err.status === 404) {
      // Nhà thờ đã lưu nhưng slug đổi: tìm lại theo church_id rồi sửa URL.
      const saved = listSaved().find((s) => s.slug === slug);
      if (saved) {
        try {
          const c = await fetchChurchById(saved.church_id);
          refreshSaved(c);
          history.replaceState(null, "", churchUrl(c.slug) + location.search);
          return render(c);
        } catch {
          // rơi xuống thông báo không tìm thấy
        }
      }
      return renderError("Không tìm thấy nhà thờ này", "Có thể đường dẫn đã cũ.", { notFound: true });
    }
    renderError("Không tải được thông tin nhà thờ", "Kiểm tra kết nối rồi tải lại trang.");
  }
}

load();
