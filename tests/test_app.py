"""一連の流れのテスト：python -m pytest -q"""
import os
import re
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="tf-test-")
os.environ["CONTENT_DIR"] = str(ROOT / "content")
os.environ["ADMIN_PASSWORD"] = "testpass1234"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app, store  # noqa: E402
from app.content import grade, normalize, parse_course  # noqa: E402

H = {"X-Requested-With": "fetch"}


@pytest.fixture(scope="module")
def admin():
    c = TestClient(app)
    r = c.post("/admin/login", data={"username": "admin", "password": "testpass1234"})
    assert r.status_code == 200 and "開催回" in r.text
    return c


def test_content_loaded():
    assert not store.errors, store.errors
    assert {"osint-basic", "osint-basic-v2", "osint-advanced"} <= set(store.courses)


def test_admin_login_wrong():
    c = TestClient(app)
    r = c.post("/admin/login", data={"username": "admin", "password": "x"})
    assert "違います" in r.text
    assert c.get("/admin", follow_redirects=False).status_code == 303


def test_flow(admin):
    r = admin.post("/admin/events", data={"name": "テスト回", "courses": ["osint-basic-v2", "osint-advanced"],
                                          "default_visible": "1"})
    eid = int(re.search(r"/admin/events/(\d+)", str(r.url)).group(1))
    admin.post(f"/admin/events/{eid}/participants", data={"lines": "User01\nuser02,A-1", "prefix": "t", "count": "3"})
    html = admin.get(f"/admin/events/{eid}").text
    assert "user01" in html and "t01" in html and "t03" in html

    p = TestClient(app)
    assert "登録されていません" in p.post("/login", data={"user_id": "nobody"}).text
    r = p.post("/login", data={"user_id": "ＵＳＥＲ01"})  # 全角・大文字でもログインできる
    assert r.url.path == "/p"
    st = p.get("/api/p/state").json()
    assert [c["id"] for c in st["courses"]] == ["osint-basic-v2", "osint-advanced"]
    kinds = [k["id"] for k in st["courses"][0]["kinds"]]
    assert kinds == ["mini", "challenge", "handson", "final"]

    # 正解が受講者に送られていないこと
    ex = p.get("/api/p/ex/osint-basic-v2/ho1").json()
    assert ex["feedback"] is None
    assert "answer" not in str(ex["questions"])

    # 自動保存 → 提出
    vals = {"q1": "A", "q2": ["ア", "イ", "ウ", "エ"], "q3": {"ア": "②", "イ": "③", "ウ": "②", "エ": "①"},
            "q4": ["a", "b"], "q5": "結論から"}
    assert p.put("/api/p/ex/osint-basic-v2/ho1", json={"values": vals}, headers=H).json()["ok"]
    assert p.put("/api/p/ex/osint-basic-v2/ho1", json={"values": vals}).status_code == 400  # CSRF ヘッダなし
    assert p.get("/api/p/ex/osint-basic-v2/ho1").json()["values"]["q1"] == "A"
    p.put("/api/p/ex/osint-basic-v2/ho1", json={"values": vals, "submit": True}, headers=H)
    assert p.put("/api/p/ex/osint-basic-v2/ho1", json={"values": vals}, headers=H).status_code == 409
    item = next(e for e in p.get("/api/p/state").json()["courses"][0]["exercises"] if e["id"] == "ho1")
    assert item["status"] == "submitted" and item["score"] is None  # 公開前は正誤を出さない

    # 進捗ボード
    b = admin.get(f"/api/a/events/{eid}/board?course=osint-basic-v2").json()
    row = next(r for r in b["rows"] if r["user_id"] == "user01")
    assert row["cells"]["ho1"]["status"] == "partial"
    assert row["cells"]["ho1"]["score"] == 3

    # 解答公開
    admin.post(f"/api/a/events/{eid}/ex/osint-basic-v2/ho1/state", json={"revealed": True}, headers=H)
    ex = p.get("/api/p/ex/osint-basic-v2/ho1").json()
    assert ex["feedback"]["q1"]["correct"] is True and ex["feedback"]["q4"]["correct"] is False
    assert not ex["editable"]

    # 集計と手動判定
    s = admin.get(f"/api/a/events/{eid}/ex/osint-basic-v2/ho1").json()
    q1 = s["questions"][0]
    assert next(d for d in q1["dist"] if d["key"] == "A")["count"] == 1
    pid = row["id"]
    # 要採点：q5（記述）を指定すると、○／× を付けるまで「採点待ち」
    assert admin.post("/api/a/review", json={"course": "osint-basic-v2", "exercise_id": "ho1",
                                             "question_ids": ["q5"], "value": True}).status_code == 400  # CSRF
    assert admin.post("/api/a/review", json={"course": "osint-basic-v2", "exercise_id": "ho1",
                                             "question_ids": ["q5"], "value": True}, headers=H).json()["count"] == 1
    b = admin.get(f"/api/a/events/{eid}/board?course=osint-basic-v2").json()
    cell = next(r for r in b["rows"] if r["user_id"] == "user01")["cells"]["ho1"]
    assert cell["status"] == "pending" and cell["pending"] == 1 and b["pending"] >= 1
    s = admin.get(f"/api/a/events/{eid}/ex/osint-basic-v2/ho1").json()
    assert s["pending"] == 1 and s["questions"][4]["review"] and s["questions"][4]["review_changed"]
    admin.post(f"/api/a/events/{eid}/manual", json={"participant_id": pid, "course": "osint-basic-v2",
                                                  "exercise_id": "ho1", "question_id": "q5", "value": 1}, headers=H)
    b = admin.get(f"/api/a/events/{eid}/board?course=osint-basic-v2").json()
    assert next(r for r in b["rows"] if r["user_id"] == "user01")["cells"]["ho1"]["score"] == 4
    assert next(r for r in b["rows"] if r["user_id"] == "user01")["cells"]["ho1"]["status"] != "pending"
    admin.post("/api/a/review", json={"course": "osint-basic-v2", "exercise_id": "ho1", "value": None}, headers=H)
    assert not admin.get(f"/api/a/events/{eid}/ex/osint-basic-v2/ho1").json()["questions"][4]["review_changed"]

    # 非表示の演習は受講者から見えない
    admin.post(f"/api/a/events/{eid}/ex/osint-basic-v2/ho2/state", json={"visible": False}, headers=H)
    assert p.get("/api/p/ex/osint-basic-v2/ho2").status_code == 403
    # ヒント公開
    assert p.get("/api/p/ex/osint-basic-v2/ho2").status_code == 403
    admin.post(f"/api/a/events/{eid}/ex/osint-basic-v2/ho2/state", json={"visible": True, "hints": [0]}, headers=H)
    assert len(p.get("/api/p/ex/osint-basic-v2/ho2").json()["hints"]) == 1

    # ダウンロード
    d = p.get("/p/download")
    assert d.status_code == 200 and "attachment" in d.headers["content-disposition"]
    assert "ハンズオン1" in d.text and "<script" not in d.text
    csv = admin.get(f"/admin/events/{eid}/export.csv").text
    assert csv.startswith("﻿") and "user01" in csv

    # 画面が表示できる
    for url in [f"/admin/events/{eid}", f"/admin/events/{eid}/ex/osint-basic-v2/ho1",
                f"/admin/events/{eid}/screen/osint-basic-v2/ho1", f"/admin/events/{eid}/participants/{pid}",
                "/admin/content", "/admin/content/osint-advanced", "/admin/content/osint-basic/key.md",
                "/admin/content/osint-basic-v2/preview/mini-ip-type", "/admin/accounts", "/admin/audit"]:
        assert admin.get(url).status_code == 200, url
    assert p.get("/p").status_code == 200

    # 終了した開催回にはログインできない
    admin.post(f"/admin/events/{eid}/settings", data={"name": "テスト回", "courses": ["osint-basic-v2"],
                                                       "status": "closed"})
    assert p.get("/api/p/state").status_code == 401

    # 削除
    admin.post(f"/admin/events/{eid}/delete", data={"confirm": "テスト回"})
    assert admin.get(f"/admin/events/{eid}").status_code == 404


def test_self_register(admin):
    admin.post("/admin/events", data={"name": "自己登録回", "courses": ["osint-basic"], "allow_self_register": "1"})
    p = TestClient(app)
    assert p.post("/login", data={"user_id": "walkin"}).url.path == "/p"


def test_grading_normalize():
    assert normalize(" hxxps://Example[.]COM. ") == "https://example.com"
    c = parse_course({"course": "t", "exercises": [{"id": "e", "kind": "mini", "questions": [
        {"id": "q", "type": "short", "prompt": "p", "answer": "SO-NET", "accept": ["So-net Corporation"],
         "auto_grade": True}]}]})
    q = c.exercises[0].questions[0]
    assert grade(q, "so-net") and grade(q, "ｓｏ－ｎｅｔ") is not None and grade(q, "So-net Corporation")
    assert grade(q, "") is None


def test_custom_kinds():
    c = parse_course({"course": "web", "kinds": [{"id": "quiz", "label": "小テスト"}],
                      "exercises": [{"id": "e", "kind": "quiz", "questions": [
                          {"id": "q", "type": "single", "prompt": "p", "options": ["はい", "いいえ"],
                           "answer": "はい", "auto_grade": True}]}]})
    assert c.kinds == [{"id": "quiz", "label": "小テスト"}] and c.exercises[0].questions[0].gradable
