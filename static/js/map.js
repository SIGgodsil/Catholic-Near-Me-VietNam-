// Bản đồ Leaflet: tile OpenStreetMap (làm nhạt bằng CSS), vị trí người dùng, vòng bán kính, ghim nhà thờ.
// CARTO basemap từ 25/9/2026 bắt buộc API key nên không dùng; độ nhạt chỉnh ở .map .leaflet-tile-pane (style.css).
/* global L */
import { reducedMotion } from "./fx.js";
import { popupHtml } from "./popup.js";

const TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
const INITIAL_VIEW = { center: [10.7769, 106.7009], zoom: 13 }; // trung tâm TP.HCM
const FAR_ZOOM = 13; // từ mức này trở xuống: nền nhạt hơn, ghim nhỏ hơn cho đỡ rối
const DROP_STAGGER_MS = 20;
const DROP_TOTAL_MS = 400;

const PIN_SVG = `
  <svg class="pin-svg" viewBox="0 0 32 42" aria-hidden="true">
    <path class="pin-body" d="M16 1C7.7 1 1 7.6 1 15.8 1 27 16 41 16 41s15-14 15-25.2C31 7.6 24.3 1 16 1z"/>
    <path class="pin-cross" d="M14.5 7h3v5h5v3h-5v10h-3V15h-5v-3h5z"/>
  </svg>`;
const FLAG_SVG = `<svg class="pin-flag" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 1.5h1.5v13H3z"/><path class="pin-flag-cloth" d="M4.5 2h8.2l-2 3.2 2 3.3H4.5z"/></svg>`;

function churchIcon(c, { saved, dropDelay }) {
  // Ghim đỏ luôn nảy khi xuất hiện; ghim thường chỉ rơi xuống khi có kết quả tìm mới.
  const enter = c.next_mass ? !reducedMotion() && "pin--bounce" : dropDelay != null && "pin--drop";
  const cls = ["pin", c.next_mass && "pin--upcoming", saved && "pin--saved", enter].filter(Boolean).join(" ");
  const style = dropDelay != null ? ` style="--drop-delay:${dropDelay}ms"` : "";
  return L.divIcon({
    className: "pin-host",
    html: `<div class="${cls}"${style}>${c.next_mass ? '<span class="pin-halo"></span>' : ""}<span class="pin-shadow"></span>${PIN_SVG}${saved ? FLAG_SVG : ""}</div>`,
    iconSize: [32, 42],
    iconAnchor: [16, 41],
    popupAnchor: [0, -36],
  });
}

const GPS_ICON = L.divIcon({ className: "user-dot", html: "<span></span>", iconSize: [24, 24], iconAnchor: [12, 12] });
const PINNED_ICON = L.divIcon({
  className: "user-pin",
  html: `<svg viewBox="0 0 28 38" aria-hidden="true"><path d="M14 1C6.8 1 1 6.7 1 13.8 1 23.5 14 37 14 37s13-13.5 13-23.2C27 6.7 21.2 1 14 1z"/><circle cx="14" cy="14" r="4.5"/></svg>`,
  iconSize: [28, 38],
  iconAnchor: [14, 37],
});

export function createMap(element, { onChurchSelect, onPinTap, useCard = () => false, isSaved = () => false } = {}) {
  const map = L.map(element, { zoomControl: false }).setView(INITIAL_VIEW.center, INITIAL_VIEW.zoom);
  L.control.zoom({ position: "topright", zoomInTitle: "Phóng to", zoomOutTitle: "Thu nhỏ" }).addTo(map);
  // OSM chặn ảnh bản đồ khi thiếu Referer; đặt rõ để trình duyệt trong Zalo/Facebook vẫn gửi.
  L.tileLayer(TILE_URL, { maxZoom: 19, attribution: ATTRIBUTION, referrerPolicy: "strict-origin-when-cross-origin" })
    .addTo(map);

  const syncZoomClass = () => element.classList.toggle("is-far", map.getZoom() <= FAR_ZOOM);
  map.on("zoomend", syncZoomClass);
  syncZoomClass();

  const userLayer = L.layerGroup().addTo(map);
  const churchLayer = L.layerGroup().addTo(map);
  const focusLayer = L.layerGroup().addTo(map); // nhà thờ chọn từ chatbot nhưng nằm ngoài kết quả tìm
  const markers = new Map(); // id -> { marker, church }
  let radiusCircle = null;

  function showUser(lat, lon, { radiusKm, accuracyM, label, pinned = false, animate = true }) {
    userLayer.clearLayers();
    focusLayer.clearLayers();
    if (accuracyM && accuracyM > 30 && !pinned) {
      L.circle([lat, lon], { radius: accuracyM, color: "#2563eb", weight: 1, fillOpacity: 0.08, interactive: false })
        .addTo(userLayer);
    }
    radiusCircle = L.circle([lat, lon], {
      radius: radiusKm * 1000, color: "#1f3a5f", weight: 1.5, dashArray: "5 5", fillColor: "#1f3a5f", fillOpacity: 0.05,
      interactive: false, className: animate ? "radius-ring radius-ring--spread" : "radius-ring",
    }).addTo(userLayer);
    const fallback = pinned ? "Vị trí đã ghim" : "Vị trí của bạn";
    L.marker([lat, lon], { icon: pinned ? PINNED_ICON : GPS_ICON, title: label || fallback, keyboard: false, zIndexOffset: 1000 })
      .bindTooltip(label || fallback, { direction: "top", offset: [0, pinned ? -34 : -10] })
      .addTo(userLayer);
    map.fitBounds(radiusCircle.getBounds(), { padding: [20, 20], animate: animate && !reducedMotion() });
  }

  // keepOpen: làm mới dữ liệu (số phút còn lại) mà vẫn giữ popup đang mở, không chạy lại hiệu ứng rơi.
  function showChurches(churches, { keepOpen = false, animate = false } = {}) {
    const openId = keepOpen ? [...markers].find(([, m]) => m.marker.isPopupOpen())?.[0] : undefined;
    churchLayer.clearLayers();
    markers.clear();
    const stagger = Math.min(DROP_STAGGER_MS, DROP_TOTAL_MS / Math.max(1, churches.length));
    churches.forEach((c, i) => {
      const dropDelay = animate && !reducedMotion() ? Math.round(i * stagger) : null;
      const marker = L.marker([c.lat, c.lon], {
        icon: churchIcon(c, { saved: isSaved(c.church_id), dropDelay }),
        title: c.name,
        alt: c.name,
        riseOnHover: true,
        zIndexOffset: c.next_mass ? 500 : 0,
      })
        .bindPopup(() => popupHtml(c), { maxWidth: 340, minWidth: 280, autoPanPaddingTopLeft: [20, 20], className: "pp-popup" })
        .on("popupopen", () => {
          marker.getElement()?.querySelector(".pin")?.classList.add("is-active");
          onChurchSelect?.(c.id, c);
        })
        .on("popupclose", () => {
          marker.getElement()?.querySelector(".pin")?.classList.remove("is-active");
          onChurchSelect?.(null);
        })
        .addTo(churchLayer);
      // Bỏ việc Leaflet tự mở popup khi bấm để tự chọn: popup (máy tính) hoặc thẻ ở đáy (điện thoại).
      marker.off("click").off("keypress");
      const select = () => {
        tapPin(marker);
        if (useCard()) {
          setActive(c.id);
          onPinTap?.(c);
        } else marker.togglePopup();
      };
      marker.on("click", select).on("keypress", (e) => e.originalEvent.key === "Enter" && select());
      markers.set(c.id, { marker, church: c });
    });
    if (openId !== undefined) markers.get(openId)?.marker.openPopup();
  }

  // Ghim nảy nhẹ khi được bấm (bấm trên bản đồ hoặc chọn từ danh sách).
  function tapPin(marker) {
    const pin = marker.getElement()?.querySelector(".pin");
    if (!pin || reducedMotion()) return;
    pin.classList.remove("pin--drop", "pin--bounce", "pin--tap");
    void pin.offsetWidth;
    pin.classList.add("pin--tap");
    pin.addEventListener("animationend", () => pin.classList.remove("pin--tap"), { once: true });
  }

  // Vẽ lại cờ vàng khi danh sách đã lưu đổi (ở tab khác hoặc trang chi tiết).
  function refreshSaved() {
    for (const { marker, church } of markers.values()) {
      const open = marker.isPopupOpen();
      marker.setIcon(churchIcon(church, { saved: isSaved(church.church_id) }));
      if (open) marker.getElement()?.querySelector(".pin")?.classList.add("is-active");
    }
  }

  // Đánh dấu ghim đang xem bằng thẻ ở đáy (điện thoại); null để bỏ.
  function setActive(id) {
    for (const [mid, { marker }] of markers) {
      marker.getElement()?.querySelector(".pin")?.classList.toggle("is-active", mid === id);
    }
  }

  function openChurch(id) {
    const m = markers.get(id);
    if (!m) return;
    map.setView(m.marker.getLatLng(), Math.max(map.getZoom(), 15), { animate: !reducedMotion() });
    m.marker.openPopup();
    tapPin(m.marker);
  }

  // Ghim bản đồ tới một nhà thờ (bấm tên trong câu trả lời của chatbot). Có trong kết quả thì dùng ghim sẵn có
  // (trả về church để trang chủ mở thẻ/popup); không có thì cắm ghim riêng kèm tên luôn hiện.
  function focusChurch({ slug, name, lat, lon }, { url, useCardFor } = {}) {
    const found = [...markers.values()].find((m) => m.church.slug === slug);
    if (found) {
      tapPin(found.marker);
      if (useCardFor) {
        setActive(found.church.id);
        return useCardFor(found.church);
      }
      map.setView(found.marker.getLatLng(), Math.max(map.getZoom(), 16), { animate: false });
      found.marker.openPopup();
      return;
    }
    focusLayer.clearLayers();
    const marker = L.marker([lat, lon], { icon: churchIcon({}, { saved: false }), title: name, alt: name, zIndexOffset: 800 })
      .bindTooltip(name, { permanent: true, direction: "top", offset: [0, -40], className: "focus-label" })
      .on("click", () => url && (location.href = url))
      .addTo(focusLayer);
    map.setView([lat, lon], Math.max(map.getZoom(), 16), { animate: false });
    marker.getElement()?.querySelector(".pin")?.classList.add("is-active");
  }

  return {
    leaflet: map,
    focusChurch,
    showUser,
    showChurches,
    openChurch,
    setActive,
    refreshSaved,
    clearUser: () => userLayer.clearLayers(),
    invalidateSize: () => map.invalidateSize(),
  };
}
