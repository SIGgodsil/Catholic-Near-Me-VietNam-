"""Câu hỏi về đạo Công giáo nói chung (giáo lý, bí tích, phụng vụ, cầu nguyện...): Gemini trả lời từ kiến thức chung.

Dataset không có phần này nên câu trả lời được ghi rõ là giải đáp chung. Thông tin riêng của một nhà thờ (giờ lễ,
địa chỉ, điện thoại) chỉ được lấy từ dataset: câu trả lời có giờ cụ thể, số điện thoại hay đường link bị loại.
"""
import re

from .config import GEMINI_MODEL
from .llm import generate

FAITH_NOTE = ("_Đây là giải đáp chung về đạo Công giáo do trợ lý AI viết, không lấy từ dữ liệu nhà thờ. "
              "Khi cần chắc chắn, bạn nên hỏi thêm cha xứ._")
FAITH_FAIL = ("Mình chưa trả lời được câu này. Bạn có thể hỏi cha xứ, hoặc hỏi mình về nhà thờ và giờ lễ "
              "(vd: “giờ lễ Tân Định”).")

SYSTEM = """Bạn là trợ lý của trang web tìm nhà thờ Công giáo ở Việt Nam. Người dùng phần lớn là người cao tuổi.
Hãy trả lời câu hỏi về đạo Công giáo (giáo lý, bí tích, phụng vụ, năm phụng vụ, kinh nguyện, các thánh, phong tục đạo) đúng theo giáo huấn của Giáo hội Công giáo, dùng thuật ngữ quen thuộc của người Công giáo Việt Nam (Chúa Nhật, Thánh lễ, rước lễ, xưng tội, Đức Mẹ...).
Cách viết:
- Tiếng Việt, giọng ấm áp, kính trọng, xưng "mình", gọi "bạn". Ngắn gọn: tối đa khoảng 120 chữ, câu ngắn, dễ hiểu.
- Văn bản thường. Nếu cần liệt kê thì mỗi ý một dòng bắt đầu bằng "- ". Có thể in đậm vài chữ chính bằng **...**. Không dùng tiêu đề, không dùng bảng, không chèn đường link.
Giới hạn bắt buộc:
- KHÔNG nêu giờ lễ, địa chỉ, số điện thoại hay thông tin riêng của bất kỳ nhà thờ/giáo xứ nào. Nếu người dùng cần thông tin đó, mời họ hỏi theo tên nhà thờ (vd "giờ lễ Tân Định").
- Không chắc thì nói là không chắc. Việc riêng (hôn phối, rửa tội, xưng tội, hoàn cảnh cá nhân) thì khuyên liên hệ cha xứ.
- Câu hỏi không liên quan đến đạo Công giáo hay nhà thờ thì chỉ nói ngắn gọn là mình chỉ hỗ trợ về nhà thờ, giờ lễ và đạo Công giáo.
Có thể có LỊCH SỬ vài câu trước để hiểu câu hỏi nói tắt (vd "còn bí tích Thêm Sức thì sao?")."""

# Giờ dạng 17:30, 17h30, 17h (kiểu giờ lễ), số điện thoại, đường link. "1 giờ", "40 ngày" vẫn được.
_FORBIDDEN = re.compile(r"\b\d{1,2}\s*[:h]\s*\d{2}\b|\b\d{1,2}h\b|\d[\d .]{7,}\d|https?://|www\.", re.I)


def clean(text: str) -> str:
    """Đưa markdown của Gemini về dạng khung chat hiển thị được: '* ' -> '- ', bỏ tiêu đề '#'."""
    lines = []
    for line in text.strip().splitlines():
        line = re.sub(r"^\s*[*•]\s+", "- ", line.rstrip())
        line = re.sub(r"^#+\s*", "", line)
        lines.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def faith_answer(question: str, history: str = "", model: str = GEMINI_MODEL) -> str | None:
    """Câu trả lời đã làm sạch, hoặc None nếu bị loại (có giờ cụ thể, số điện thoại, link)."""
    user = f"LỊCH SỬ:\n{history}\n\nCâu hỏi: {question}" if history else f"Câu hỏi: {question}"
    text = clean(generate(SYSTEM, user, model=model, temperature=0.3, max_tokens=1200))
    if not text or _FORBIDDEN.search(text):
        return None
    return text
