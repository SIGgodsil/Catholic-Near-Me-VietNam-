// Trang chờ đề nghị cập nhật: chỉ hiện nhà thờ đang nói tới (nếu có ?church=) và link quay lại. Không gửi dữ liệu.
import { fetchChurch } from "./api.js";
import { churchUrl, esc } from "./format.js";
import "./fx.js";

const MUC = { "gio-le": "giờ lễ", "giai-toi": "giờ giải tội và chầu Thánh Thể", "luoc-su": "lược sử" };

const params = new URLSearchParams(location.search);
const slug = params.get("church");
const box = document.getElementById("request-church");

if (slug) {
  try {
    const c = await fetchChurch(slug);
    const muc = MUC[params.get("muc")];
    box.innerHTML = `
      <p>Bạn đang muốn cập nhật${muc ? ` ${esc(muc)}` : " thông tin"} của <strong>${esc(c.name)}</strong>.</p>
      <a class="btn btn-secondary btn-sm fx-ripple" href="${esc(churchUrl(c.slug))}">Quay lại trang ${esc(c.name)}</a>`;
    const back = document.getElementById("back-link");
    back.href = churchUrl(c.slug);
    back.querySelector("span").textContent = "Về trang nhà thờ";
  } catch {
    // Không tìm thấy nhà thờ thì chỉ hiện phần giới thiệu chung.
  }
}
