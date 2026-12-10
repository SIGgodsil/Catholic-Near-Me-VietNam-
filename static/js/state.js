// Trạng thái dùng chung giữa bản đồ và chatbot. Chatbot chỉ đọc vị trí, không điều khiển bản đồ.
export const state = {
  location: null, // { lat, lon, label }
  radiusKm: null, // bán kính người dùng đang chọn trên bản đồ; chatbot dùng cho câu hỏi "gần tôi"
  church: null, // nhà thờ người dùng đang mở (popup/thẻ trên bản đồ, trang chi tiết); chatbot gợi ý câu hỏi theo nó
};
