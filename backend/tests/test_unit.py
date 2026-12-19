"""Unit tests: pure functions (no DB)."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.clock import fmt_range, reminder_due
from app.errors import ValidationFailed
from app.security import is_local_only_domain, mask_contact, mask_text, normalize_contact
from app.services import planner, render
from app.services.report import suggestions


def ev(**kw):
    base = dict(title="听见黎黄陂路｜街巷声音采集工作坊", subtitle="", theme="街巷声音采集", timezone="Asia/Shanghai",
                start_at=datetime.fromisoformat("2026-12-26T14:00:00+08:00"), end_at=datetime.fromisoformat("2026-12-26T16:00:00+08:00"),
                checkin_time="13:40", location="黎黄陂路街区模拟集合点", meet_point="黎黄陂路街区模拟集合点", fee_cents=0, capacity=24,
                budget_cents=60000, equipment={"录音笔": 6, "地图": 24}, owners=["林青", "陈禾"])
    base.update(kw)
    return SimpleNamespace(**base)


@pytest.mark.parametrize("raw,kind,norm", [
    ("138 0013 8000", "phone", "13800138000"), ("+86-13800138000", "phone", "13800138000"),
    ("Test01@Example.INVALID", "email", "test01@example.invalid")])
def test_normalize_contact(raw, kind, norm):
    assert normalize_contact(raw) == (kind, norm)


@pytest.mark.parametrize("raw", ["", "   ", "12345", "abc@", "1380013800", "@x.com"])
def test_normalize_contact_rejects(raw):
    with pytest.raises(ValidationFailed):
        normalize_contact(raw)


def test_masking():
    assert mask_contact("phone", "13800138000") == "138****8000"
    assert mask_contact("email", "test01@example.invalid") == "te***@example.invalid"
    assert "13800138000" not in mask_text("call 13800138000 or test01@example.invalid")
    assert "test01@" not in mask_text("test01@example.invalid")


def test_local_only_domains():
    assert is_local_only_domain("a@example.invalid") and is_local_only_domain("b@example.com")
    assert not is_local_only_domain("someone@qq.com")


def test_reminder_due_is_day_before_1400_shanghai():
    due = reminder_due(datetime.fromisoformat("2026-12-26T14:00:00+08:00"))
    assert due == datetime(2026, 12, 25, 6, 0, tzinfo=timezone.utc)
    # start given in UTC late evening still maps to the Shanghai calendar day
    due2 = reminder_due(datetime(2026, 12, 25, 17, 30, tzinfo=timezone.utc))  # = 12-26 01:30 +08
    assert due2 == datetime(2026, 12, 25, 6, 0, tzinfo=timezone.utc)
    assert fmt_range(datetime.fromisoformat("2026-12-26T15:00:00+08:00"), datetime.fromisoformat("2026-12-26T17:00:00+08:00")) == "2026.12.26 15:00–17:00"


def test_rules_plan_derives_groups_from_inputs():
    p = planner.rules_plan(ev())
    assert (p["groups"]["count"], p["groups"]["size"]) == (6, 4)
    p2 = planner.rules_plan(ev(capacity=30, equipment={"录音笔": 5}))
    assert (p2["groups"]["count"], p2["groups"]["size"]) == (5, 6)
    p3 = planner.rules_plan(ev(capacity=10, equipment={}, title="江汉关钟声共读会", theme="阅读"))
    assert p3["groups"]["count"] * p3["groups"]["size"] >= 10 and "共读" in p3["timeline"][2]["title"]


def test_rules_plan_valid_and_within_budget():
    e = ev()
    plan, v = planner.validate_plan(planner.rules_plan(e), e)
    assert v["ok"], v
    assert plan["budget"]["total_cents"] <= e.budget_cents
    assert plan["timeline"][0]["time"] == "13:40" and plan["rain_plan"] and plan["safety_plan"]
    assert all(t["owner"] in e.owners for t in plan["timeline"])


def test_validator_catches_unexecutable_plan():
    e = ev()
    plan = planner.rules_plan(e)
    plan["groups"] = {"count": 8, "size": 3, "note": ""}  # 8 groups but only 6 recorders
    plan["timeline"][-1]["time"] = "17:30"  # outside window
    plan["budget"]["items"].append({"name": "超支", "qty": 1, "unit_cents": 999999, "subtotal_cents": 0, "note": ""})
    _, v = planner.validate_plan(plan, e)
    assert not v["ok"]
    joined = " ".join(v["errors"])
    assert "录音设备" in joined and "活动时段" in joined and "预算" in joined


def test_validator_rejects_bad_structure():
    plan, v = planner.validate_plan({"summary": "x"}, ev())
    assert plan is None and not v["ok"] and v["errors"]


def test_poster_render_checks_glyphs_and_margins():
    info = {"title_main": "听见黎黄陂路", "title_sub": "街巷声音采集工作坊", "date_line": "2026.12.26 14:00–16:00",
            "location": "黎黄陂路街区模拟集合点", "fee_line": "免费 · 限24人 · 13:40 签到",
            "register_url": "http://127.0.0.1:6124/events/x-1/register", "illustration": True}
    png, pdf, texts = render.render_poster(info)
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and pdf[:5] == b"%PDF-"
    from app.judge.runner import pdf_text, qr_decode
    assert qr_decode(png) == info["register_url"]
    t = pdf_text(pdf)
    for s in ("听见黎黄陂路", "2026.12.26 14:00–16:00", "黎黄陂路街区模拟集合点", "限24人"):
        assert s in t
    # a very long location is shrunk to stay inside the print-safe margin
    long = dict(info, location="武汉市江岸区黎黄陂路与胜利街交汇处西北角历史建筑群门前广场东侧集合点，沿街步行三分钟")
    ops = render.poster_scene(long)
    assert render.check_scene(ops) == []
    assert "".join(o[3] for o in ops if o[0] == "text" and o[1] == 176 and "武汉" in o[3] or (o[0] == "text" and o[1] == 176 and "沿街" in o[3]))
    with pytest.raises(render.RenderError):
        render.poster_scene(dict(info, location="很长" * 60))


def test_long_poster_title_breaks_into_two_lines_inside_the_safe_area():
    """Real-run finding (new theme, 21-char title): a single line could not fit even at the minimum size,
    so publishing produced no poster. Long titles now break at a separator into two lines."""
    from app.judge.runner import pdf_text, qr_decode
    info = {"title_main": "江岸老照片里的“汉口之夏”·一元街社区夜话会", "title_sub": "翻一本旧相册，讲一段老街坊",
            "date_line": "2027.01.16 18:30–20:30", "location": "江岸区一元街社区文化活动室", "fee_line": "免费 · 限20人 · 18:10 签到",
            "register_url": "http://127.0.0.1:6124/events/x-2/register", "illustration": False}
    ops = render.poster_scene(info)
    assert render.check_scene(ops) == []
    titles = [o for o in ops if o[0] == "text" and o[4] == "serif_black"]
    assert [o[3] for o in titles] == ["江岸老照片里的“汉口之夏”", "一元街社区夜话会"]
    assert titles[0][5] == titles[1][5] >= 56 and titles[1][2] > titles[0][2]
    sub = [o for o in ops if o[0] == "text" and o[3] == info["title_sub"]][0]
    assert sub[2] - sub[5] > titles[1][2]  # subtitle sits below the second title line
    png, pdf, _ = render.render_poster(info)
    assert qr_decode(png) == info["register_url"]
    flat = pdf_text(pdf).replace(" ", "").replace("\n", "")
    assert "江岸老照片里的“汉口之夏”" in flat and "一元街社区夜话会" in flat
    assert render.split_title_lines("这是一个没有任何分隔符号但是非常长的标题") == ["这是一个没有任何分隔", "符号但是非常长的标题"]
    too_long = dict(info, title_main="很长" * 30)  # still refused, never printed beyond the safe area
    assert any("越出安全边距" in p for p in render.check_scene(render.poster_scene(too_long)))
    with pytest.raises(render.RenderError):
        render.render_poster(too_long)


def test_poster_pdf_embeds_each_weight_as_its_own_font():
    """Regression: static weights once shared one internal name, so the PDF writer merged
    them into a single embedded font (wrong widths, clipped date/URL in the PDF only)."""
    import io
    import pypdf
    info = {"title_main": "听见黎黄陂路", "title_sub": "街巷声音采集工作坊", "date_line": "2026.12.26 14:00–16:00",
            "location": "黎黄陂路街区模拟集合点", "fee_line": "免费 · 限24人 · 13:40 签到",
            "register_url": "http://127.0.0.1:6124/events/lihuangpi-abc123/register", "illustration": True}
    _, pdf, _ = render.render_poster(info)
    page = pypdf.PdfReader(io.BytesIO(pdf)).pages[0]
    names = [str(f.get_object()["/BaseFont"]).split("+")[-1] for f in page["/Resources"]["/Font"].values()
             if f.get_object().get("/Subtype") == "/TrueType"]
    assert {"NotoSerifSC-Black", "NotoSerifSC-SemiBold", "NotoSansSC-Regular", "NotoSansSC-Bold"} <= set(names), names
    # every text line keeps its own width: the full URL and the privacy note survive extraction
    t = page.extract_text()
    assert info["register_url"] in t and "活动结束后按期删除" in t
    # Regression: char spacing (Tc) of the letter-spaced subtitle once leaked into every later line
    # (Tc is graphics state and survives ET). Track Tc through q/Q and count text shows drawn with Tc≠0.
    from pypdf.generic import ContentStream
    cs = ContentStream(page.get_contents(), page.pdf)
    stack, tc, spaced, plain = [], 0.0, 0, 0
    for operands, op in cs.operations:
        if op == b"q":
            stack.append(tc)
        elif op == b"Q":
            tc = stack.pop()
        elif op == b"Tc":
            tc = float(operands[0])
        elif op in (b"Tj", b"TJ", b"'", b'"'):
            if tc:
                spaced += 1
            else:
                plain += 1
    assert spaced == 1, f"only the subtitle may be letter-spaced, got {spaced} spaced text shows"
    assert plain >= 8


def test_poster_missing_glyph_detected():
    assert render.missing_glyphs("听见\U0001F600", "sans") == ["\U0001F600"]


def test_report_pdf_zero_denominator():
    rep = {"event": {"title": "空活动", "location": "某地"}, "when": "2026.12.26 14:00–16:00", "status_label": "已结束", "generated_label": "x",
           "stats": {"capacity": 10, "registered": 0, "remaining": 10, "arrived": 0, "absent": 0, "cancelled": 0, "attendance_rate": None,
                     "reminders": {"confirmation": {"targets": 0, "delivered": 0, "accepted": 0, "failed": 0},
                                   "reminder": {"targets": 0, "delivered": 0, "accepted": 0, "failed": 0}},
                     "sounds": {"total": 0, "by_category": []}}, "review_text": "", "next_actions": [], "suggestions": suggestions({"registered": 0, "capacity": 10}, 0)}
    from app.judge.runner import pdf_text
    t = pdf_text(render.render_report_pdf(rep))
    assert "—" in t and "分母为 0" in t


def test_suggestions_are_data_driven():
    st = {"registered": 20, "capacity": 24, "remaining": 4, "arrived": 18, "absent": 2, "attendance_rate": 0.9,
          "reminders": {"confirmation": {"targets": 20, "delivered": 20}, "reminder": {"targets": 20, "delivered": 19}},
          "sounds": {"total": 36, "by_category": [{"category": "脚步声", "count": 16}, {"category": "门铃声", "count": 12}, {"category": "风声", "count": 8}]}}
    texts = " ".join(s["text"] + s["basis"] for s in suggestions(st, 6))
    assert "未到 2 人" in texts and "90%" in texts and "防风罩" in texts and "1 人未确认送达" in texts


def test_dotenv_never_loads_voice_over_credentials(tmp_path, monkeypatch):
    """The Doubao TTS key in .env is for the judge-video narration only: the product process must not hold it."""
    import os

    from app import config

    f = tmp_path / ".env"
    f.write_text("VOLC_TTS_API_KEY=video-only-value\nDOUBAO_TTS_TOKEN=x\nSAIG24_DOTENV_PROBE=ok\n", encoding="utf-8")
    for k in ("VOLC_TTS_API_KEY", "DOUBAO_TTS_TOKEN", "SAIG24_DOTENV_PROBE"):
        monkeypatch.delenv(k, raising=False)
    config._load_dotenv(f)
    assert os.environ.get("SAIG24_DOTENV_PROBE") == "ok"
    assert "VOLC_TTS_API_KEY" not in os.environ and "DOUBAO_TTS_TOKEN" not in os.environ
    monkeypatch.delenv("SAIG24_DOTENV_PROBE", raising=False)


def test_qr_decode_falls_back_when_classic_detector_misses(monkeypatch):
    """Real finding: on the 江滩 poster OpenCV's classic detector returned '' at 1:1 although the QR was valid.
    decode_qr tries other decoders; it returns the exact encoded value, never a guess, and None for no code."""
    import io

    import cv2
    import qrcode

    from app.qrscan import decode_qr
    url = "http://127.0.0.1:5124/events/jiangtan-abc123/register"
    buf = io.BytesIO(); qrcode.make(url).save(buf, format="PNG"); png = buf.getvalue()
    assert decode_qr(png) == (url, "QRCodeDetector")

    class Blind:  # simulate the classic detector locking onto the wrong quadrilateral
        def detectAndDecode(self, img):
            return "", None, None
    monkeypatch.setattr(cv2, "QRCodeDetector", Blind)
    val, how = decode_qr(png)
    assert val == url and how == "QRCodeDetectorAruco"
    blank = io.BytesIO(); __import__("PIL.Image", fromlist=["Image"]).new("RGB", (400, 400), "white").save(blank, format="PNG")
    monkeypatch.undo()
    assert decode_qr(blank.getvalue()) == (None, "none")
    assert decode_qr(b"not a png") == (None, "unreadable")
