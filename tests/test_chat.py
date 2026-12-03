"""Chatbot qua API và câu hỏi "gần tôi". Phần LLM được giả lập để test không cần gọi Gemini."""
import pytest
from fastapi.testclient import TestClient

import server.main as main
import src.bot as bot
import src.llm as llm
from src.db import Filters, churches
from src.llm import LLMError

client = TestClient(main.app)

TAN_DINH = (10.7884, 106.6906)
HA_NOI = (21.0285, 105.8542)


@pytest.fixture
def fake_llm(monkeypatch):
    """Giả lập extract(): mọi câu hỏi đều thành bộ lọc 'liệt kê', không có tên/địa điểm."""
    monkeypatch.setattr(bot, "extract", lambda q, model=None, history="": (Filters(intent="liet_ke"), {}))


# ---------- "gần tôi" trong module dùng chung ----------

def test_near_me_without_location_asks_back(fake_llm):
    r = bot.answer("nhà thờ gần tôi")
    assert r.status == "clarify" and "vị trí" in r.text


def test_near_me_lists_churches_within_3km_nearest_first(fake_llm):
    r = bot.answer("nhà thờ gần tôi", near=TAN_DINH)
    assert r.status == "ok" and r.hits
    dists = [h.distance_km for h in r.hits]
    assert all(d <= 3 for d in dists) and dists == sorted(dists)
    assert "bán kính 3 km" in r.text
    # Nhiều hơn 8 nhà thờ thì chi tiết nằm trong bảng, có cột khoảng cách.
    assert len(r.hits) > 8 and all("Khoảng cách" in row for row in r.table)
    assert r.table[0]["Nhà thờ"] == r.hits[0].name


def test_near_me_far_away(fake_llm):
    r = bot.answer("nhà thờ nào gần đây", near=HA_NOI)
    assert r.status == "not_found" and "3 km" in r.text


def test_near_me_uses_chosen_radius(fake_llm):
    small = bot.answer("nhà thờ gần tôi", near=TAN_DINH, radius_km=0.5)
    big = bot.answer("nhà thờ gần tôi", near=TAN_DINH, radius_km=5)
    assert small.hits and all(h.distance_km <= 0.5 for h in small.hits)
    assert "bán kính 500 m" in small.text and "bán kính 5 km" in big.text
    assert len(big.hits) > len(small.hits) and max(h.distance_km for h in big.hits) > 3


def test_radius_text():
    assert [bot.radius_text(k) for k in (0.5, 1, 2, 3, 5, 1.5)] == ["500 m", "1 km", "2 km", "3 km", "5 km", "1,5 km"]


def test_follow_up_keeps_nearby_churches(fake_llm):
    first = bot.answer("nhà thờ gần tôi", near=TAN_DINH)
    again = bot.answer("trong đó nhà thờ nào có lễ", near=TAN_DINH, context=first.context)
    assert {h.id for h in again.hits} <= {h.id for h in first.hits}


# ---------- Nhớ 2 câu trước ----------

def scripted_extract(monkeypatch, answers):
    """Giả lập extract() theo từng câu hỏi; ghi lại lịch sử bot gửi cho LLM."""
    seen = []

    def fake(q, model=None, history=""):
        seen.append(history)
        f, debug = answers[q]
        return Filters(**f), dict(debug)

    monkeypatch.setattr(bot, "extract", fake)
    return seen


def test_remembers_church_from_two_questions_back(monkeypatch):
    answers = {
        "giờ lễ Tân Định": ({"intent": "gio_le", "name": "Tân Định"}, {}),
        "còn Vườn Xoài thì sao": ({"intent": "gio_le", "name": "Vườn Xoài"}, {}),
    }
    seen = scripted_extract(monkeypatch, answers)
    r1 = bot.answer("giờ lễ Tân Định")
    r2 = bot.answer("còn Vườn Xoài thì sao", context=r1.context)
    tan_dinh = r1.hits[0]
    answers["nhà thờ lúc nãy Chúa Nhật có lễ chiều không"] = (
        {"intent": "gio_le", "name": tan_dinh.name, "days": [6]}, {"name_from_history": True})
    r3 = bot.answer("nhà thờ lúc nãy Chúa Nhật có lễ chiều không", context=r2.context)

    assert seen[0] == ""                                   # câu đầu chưa có lịch sử
    assert "giờ lễ Tân Định" in seen[2] and "còn Vườn Xoài thì sao" in seen[2]
    assert tan_dinh.name in seen[2]                        # LLM thấy tên nhà thờ đã trả lời
    # Đúng các nhà thờ đã trả lời ở câu 1 (có 2 nhà thờ cùng tên Tân Định ở 2 giáo phận).
    assert r3.status == "ok" and {h.id for h in r3.hits} == {h.id for h in r1.hits if h.name == tan_dinh.name}
    assert "Hiểu theo các câu trước" in r3.text and all(set(h.masses) == {6} for h in r3.hits)


def test_history_keeps_only_two_turns(fake_llm):
    ctx = None
    for q in ("nhà thờ gần tôi", "câu hai", "câu ba"):
        ctx = bot.answer(q, near=TAN_DINH, context=ctx).context
    assert [t.question for t in ctx.turns] == ["câu hai", "câu ba"]


def test_unknown_history_name_falls_back_to_name_search(monkeypatch):
    # Tên LLM lấy từ lịch sử nhưng không khớp nhà thờ đã trả lời: tìm theo tên như bình thường.
    scripted_extract(monkeypatch, {"x": ({"intent": "gio_le", "name": "Tân Định"}, {"name_from_history": True})})
    r = bot.answer("x")
    assert r.status == "ok" and any("Tân Định" in h.name for h in r.hits)


def test_reply_links_church_names(monkeypatch):
    scripted_extract(monkeypatch, {"giờ lễ Tân Định": ({"intent": "gio_le", "name": "Tân Định"}, {})})
    r = bot.answer("giờ lễ Tân Định")
    h = r.hits[0]
    assert h.slug and h.lat is not None and f"**[{h.name}](/nha-tho/{h.slug})**" in r.text


# ---------- API ----------

def test_chat_api_location_and_radius(monkeypatch):
    seen = {}

    def fake_answer(q, context=None, near=None, radius_km=None, **kw):
        seen.update(q=q, context=context, near=near, radius_km=radius_km)
        return bot.BotResponse("Trả lời thử", status="ok")

    monkeypatch.setattr(main, "answer", fake_answer)
    r1 = client.post("/api/chat", json={"message": "  xin chào  ", "lat": TAN_DINH[0], "lon": TAN_DINH[1]}).json()
    assert r1["reply"] == "Trả lời thử" and r1["context"] is None
    assert seen["q"] == "xin chào" and seen["near"] == TAN_DINH and seen["context"] is None
    assert seen["radius_km"] == bot.NEAR_RADIUS_KM  # không gửi bán kính thì dùng mặc định

    client.post("/api/chat", json={"message": "gần tôi", "lat": TAN_DINH[0], "lon": TAN_DINH[1], "radius_km": 0.5})
    assert seen["radius_km"] == 0.5
    assert client.post("/api/chat", json={"message": "x", "radius_km": 50}).status_code == 422


def test_chat_api_context_round_trip(monkeypatch):
    # Server không lưu gì: ngữ cảnh trả về ở câu trước được trình duyệt gửi lại (chạy được trên Vercel).
    seen = scripted_extract(monkeypatch, {
        "giờ lễ Tân Định": ({"intent": "gio_le", "name": "Tân Định"}, {}),
        "nhà thờ đó chiều Chúa Nhật": ({"intent": "gio_le", "days": [6], "time_from": 780, "time_to": 1079}, {}),
    })
    monkeypatch.setattr(main, "CHAT_NATURAL", False)
    r1 = client.post("/api/chat", json={"message": "giờ lễ Tân Định"}).json()
    assert r1["context"]["filters"]["name"] == "Tân Định" and r1["context"]["turns"][0]["q"] == "giờ lễ Tân Định"
    r2 = client.post("/api/chat", json={"message": "nhà thờ đó chiều Chúa Nhật", "context": r1["context"]}).json()
    assert "giờ lễ Tân Định" in seen[1]                         # LLM thấy câu trước
    assert r2["status"] == "ok" and "Tân Định" in r2["reply"] and "16:00" in r2["reply"]
    assert [t["q"] for t in r2["context"]["turns"]] == ["giờ lễ Tân Định", "nhà thờ đó chiều Chúa Nhật"]


def test_chat_api_rejects_bad_context():
    ok = {"filters": {"intent": "gio_le"}, "hit_ids": [], "turns": []}
    bad = [
        {**ok, "filters": {"intent": "gio_le", "days": [9]}},
        {**ok, "filters": {"intent": "xoa_db"}},
        {**ok, "turns": [{"q": "a", "hits": []}] * 3},
        {**ok, "turns": [{"q": "a" * 501, "hits": []}]},
    ]
    for ctx in bad:
        assert client.post("/api/chat", json={"message": "hi", "context": ctx}).status_code == 422, ctx


def test_chat_api_llm_down(monkeypatch):
    def down(*a, **kw):
        raise LLMError("Không kết nối được Gemini")

    monkeypatch.setattr(main, "answer", down)
    r = client.post("/api/chat", json={"message": "giờ lễ Tân Định"})
    assert r.status_code == 503 and r.json()["detail"] == main.LLM_DOWN


def test_chat_api_llm_quota(monkeypatch):
    def quota(*a, **kw):
        raise LLMError("429", quota=True)

    monkeypatch.setattr(main, "answer", quota)
    r = client.post("/api/chat", json={"message": "giờ lễ Tân Định"})
    assert r.status_code == 503 and r.json()["detail"] == main.LLM_QUOTA


def test_llm_requires_key(monkeypatch):
    monkeypatch.setattr(llm, "GEMINI_API_KEY", "")
    with pytest.raises(LLMError):
        llm.generate("sys", "hi")


def test_chat_api_rejects_empty_and_too_long():
    assert client.post("/api/chat", json={"message": ""}).status_code == 422
    assert client.post("/api/chat", json={"message": "a" * 501}).status_code == 422


def test_chat_api_returns_church_coordinates(monkeypatch):
    hit = bot.ChurchHit(1, "Tân Định", "Tân Định", "289 Hai Bà Trưng", "", "", slug="tan-dinh", lat=10.79, lon=106.69)
    no_coords = bot.ChurchHit(2, "X", "X", "", "", "", slug="x")
    monkeypatch.setattr(main, "answer", lambda q, **kw: bot.BotResponse("ok", hits=[hit, no_coords]))
    r = client.post("/api/chat", json={"message": "hi"}).json()
    assert r["churches"] == [{"slug": "tan-dinh", "name": "Tân Định", "lat": 10.79, "lon": 106.69}]



def test_church_count_matches_scope_note():
    # SCOPE_NOTE ghi cứng số nhà thờ; nhắc cập nhật khi đổi dataset.
    assert f"{len(churches())} nhà thờ" in bot.SCOPE_NOTE


def test_toi_nay_means_today():
    import datetime as dt

    from src.extract import rule_days
    sun = dt.date(2026, 10, 25)
    assert rule_days("nhà thờ nào có lễ tối nay", today=sun) == [6]
    assert rule_days("le sang nay o go vap", today=sun) == [6]
    assert rule_days("lễ tối thứ 7", today=sun) == [5]


def test_llm_sends_schema_and_parses_reply(monkeypatch):
    sent = {}

    class Resp:
        status_code = 200
        text = ""

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "nghĩ", "thought": True}, {"text": '{"a":1}'}]}}]}

    def fake_post(url, json, timeout, headers):
        sent.update(url=url, body=json, headers=headers)
        return Resp()

    monkeypatch.setattr(llm, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(llm.httpx, "post", fake_post)
    assert llm.generate("sys", "hi", model="m", json_schema={"type": "object"}) == '{"a":1}'
    assert sent["url"].endswith("/models/m:generateContent") and sent["headers"]["x-goog-api-key"] == "test-key"
    cfg = sent["body"]["generationConfig"]
    assert cfg["responseMimeType"] == "application/json" and cfg["responseJsonSchema"] == {"type": "object"}


def test_llm_retries_when_overloaded(monkeypatch):
    codes = [503, 503, 200]

    class Resp:
        text = "busy"

        def __init__(self):
            self.status_code = codes.pop(0)

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

    monkeypatch.setattr(llm, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **kw: Resp())
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    assert llm.generate("sys", "hi") == "ok" and not codes


# ---------- Câu hỏi về đạo và câu trả lời tự nhiên ----------

import src.answer as answer_mod  # noqa: E402
import src.faith as faith  # noqa: E402


def test_faith_question_goes_to_gemini_and_keeps_context(monkeypatch):
    scripted_extract(monkeypatch, {
        "giờ lễ Tân Định": ({"intent": "gio_le", "name": "Tân Định"}, {}),
        "Mùa Vọng là gì?": ({"intent": "giao_ly"}, {}),
    })
    asked = {}
    monkeypatch.setattr(bot, "faith_answer", lambda q, history, model: asked.update(q=q, h=history) or "Mùa Vọng là ...")
    r1 = bot.answer("giờ lễ Tân Định")
    r2 = bot.answer("Mùa Vọng là gì?", context=r1.context)
    assert r2.status == "faith" and r2.text.startswith("Mùa Vọng là ...") and faith.FAITH_NOTE in r2.text
    assert "giờ lễ Tân Định" in asked["h"] and not r2.hits
    assert r2.context.filters.name == "Tân Định"   # câu hỏi về đạo không làm mất ngữ cảnh nhà thờ


def test_faith_answer_rejected_falls_back(monkeypatch):
    scripted_extract(monkeypatch, {"x": ({"intent": "giao_ly"}, {})})
    monkeypatch.setattr(bot, "faith_answer", lambda q, history, model: None)
    assert bot.answer("x").text == faith.FAITH_FAIL


def test_faith_answer_blocks_specific_times_phone_links(monkeypatch):
    for bad in ("Lễ lúc 17:30 nhé", "Có lễ 6h sáng", "Gọi 0283 829 0093", "Xem https://x.vn"):
        monkeypatch.setattr(faith, "generate", lambda *a, _t=bad, **k: _t)
        assert faith.faith_answer("q") is None, bad
    monkeypatch.setattr(faith, "generate", lambda *a, **k: "* Giữ chay **1 giờ** trước khi rước lễ\n## Lưu ý")
    assert faith.faith_answer("q") == "- Giữ chay **1 giờ** trước khi rước lễ\nLưu ý"


def test_church_specific_faith_question_uses_data(monkeypatch):
    scripted_extract(monkeypatch, {"bổn mạng Tân Định": ({"intent": "giao_ly", "name": "Tân Định"}, {})})
    monkeypatch.setattr(bot, "faith_answer", lambda *a: pytest.fail("không được hỏi Gemini"))
    r = bot.answer("bổn mạng Tân Định")
    assert r.status == "ok" and r.hits


def test_grounded_reply_checks_numbers():
    facts = "1. Nhà thờ Tân Định | điện thoại: 028 3829 0093 | giờ lễ: Chúa Nhật: 5:00, 16:00, 17:30"
    assert answer_mod.grounded_reply("Chúa Nhật có **2** lễ chiều lúc **16:00** và **17:30**.", facts, "q")
    assert not answer_mod.grounded_reply("Có lễ lúc **18:00**.", facts, "q")         # giờ không có trong dữ liệu
    assert not answer_mod.grounded_reply("Lễ khoảng 7 giờ tối.", facts, "q")          # giờ bịa viết bằng chữ
    assert not answer_mod.grounded_reply("Nhà thờ xây năm 1876.", facts, "q")         # năm không có trong dữ liệu
    assert not answer_mod.grounded_reply("Xem www.tgpsaigon.net", facts, "q")


def test_natural_reply_used_only_when_grounded(monkeypatch):
    scripted_extract(monkeypatch, {"giờ lễ Vườn Xoài": ({"intent": "gio_le", "name": "Vườn Xoài"}, {})})
    monkeypatch.setattr(answer_mod, "generate", lambda *a, **k: "Vườn Xoài có lễ Chúa Nhật lúc **19:00** nhé.")
    good = bot.answer("giờ lễ Vườn Xoài", use_llm_intro=True)
    assert good.text.startswith("Vườn Xoài có lễ") and good.debug["llm_intro_used"]
    monkeypatch.setattr(answer_mod, "generate", lambda *a, **k: "Có lễ lúc **23:45** nhé.")
    bad = bot.answer("giờ lễ Vườn Xoài", use_llm_intro=True)
    assert "23:45" not in bad.text and not bad.debug["llm_intro_used"]


def test_natural_reply_survives_gemini_error(monkeypatch):
    scripted_extract(monkeypatch, {"giờ lễ Vườn Xoài": ({"intent": "gio_le", "name": "Vườn Xoài"}, {})})

    def down(*a, **k):
        raise LLMError("429", quota=True)

    monkeypatch.setattr(answer_mod, "generate", down)
    r = bot.answer("giờ lễ Vườn Xoài", use_llm_intro=True)
    assert r.status == "ok" and r.hits
