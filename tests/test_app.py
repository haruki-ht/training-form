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
    assert row["cells"]["ho1"]["unchecked"] == 1  # 記述 q5 は要採点ではないが、未確認の印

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
    # ボードの下の欄：採点キューに user01 の Q5、最近の動きに提出、未ログインの受講者は「手が止まっている」
    act = admin.get(f"/api/a/events/{eid}/activity").json()
    qi = next(x for x in act["queue"] if x["user_id"] == "user01")
    assert (qi["exercise_id"], qi["question_id"], qi["qno"]) == ("ho1", "q5", 5) and act["queue_total"] >= 1
    assert any(x["user_id"] == "user01" and x["kind"] == "submit" and x["exercise_id"] == "ho1" for x in act["feed"])
    assert {x["user_id"]: x["reason"] for x in act["stuck"]}.get("t01") == "never"
    assert "user01" not in {x["user_id"] for x in act["stuck"]}  # いま画面を開いている
    # 入力中のまま 10 分以上保存がない → 「入力が止まっている」
    from app.main import db as _db
    p.put("/api/p/ex/osint-basic-v2/ch1-1", json={"values": {"q1": "x"}}, headers=H)
    _db.x("UPDATE submissions SET updated_at='2020-01-01T00:00:00+09:00' WHERE participant_id=? AND exercise_id='ch1-1'", (row["id"],))
    st1 = next(x for x in admin.get(f"/api/a/events/{eid}/activity").json()["stuck"] if x["user_id"] == "user01")
    assert st1["reason"] == "idle" and st1["draft"]["exercise_id"] == "ch1-1"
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


def test_columns_list_of_dicts_rejected():
    from app.content import ContentError
    with pytest.raises(ContentError):
        parse_course({"course": "x", "exercises": [{"id": "e", "questions": [
            {"id": "q", "type": "grid_text", "prompt": "p", "rows": ["a"], "columns": [{"key": "k", "label": "L"}]}]}]})


def test_custom_kinds():
    c = parse_course({"course": "web", "kinds": [{"id": "quiz", "label": "小テスト"}],
                      "exercises": [{"id": "e", "kind": "quiz", "questions": [
                          {"id": "q", "type": "single", "prompt": "p", "options": ["はい", "いいえ"],
                           "answer": "はい", "auto_grade": True}]}]})
    assert c.kinds == [{"id": "quiz", "label": "小テスト"}] and c.exercises[0].questions[0].gradable


def test_content_edit(tmp_path):
    """画面からの編集：変えた項目だけが YAML で変わり、コメントは残る。"""
    import shutil

    import yaml

    from app import content_edit
    src = ROOT / "content" / "osint-basic-v2.yaml"
    path = tmp_path / src.name
    shutil.copy(src, path)
    c = parse_course(yaml.safe_load(path.read_text(encoding="utf-8")), path.name)
    data = {"title": "ハンズオン1：新しい題", "questions": {
        "q1": {"answer": "B", "explanation": "1行目\n2行目"},
        "q5": {"review": True}}}
    h = content_edit.file_hash(path.read_text(encoding="utf-8"))
    text, new = content_edit.edit_exercise(path, c, "ho1", data, h)
    e = new.exercise("ho1")
    assert e.title == "ハンズオン1：新しい題" and e.questions[0].answer == "B"
    assert e.questions[0].explanation == "1行目\n2行目" and e.questions[4].review
    old = path.read_text(encoding="utf-8").splitlines()
    assert text.splitlines()[:4] == old[:4]  # 先頭のコメントがそのまま
    import difflib
    added = [ln[1:].strip() for ln in difflib.unified_diff(old, text.splitlines(), lineterm="", n=0)
             if ln[:1] == "+" and ln[:3] != "+++"]
    assert added == ["title: ハンズオン1：新しい題", "answer: B", "auto_grade: true", "explanation: |",
                     "1行目", "2行目", "review: true"], added
    # 古い版を元にした保存は拒否
    with pytest.raises(Exception):
        content_edit.edit_exercise(path, c, "ho1", data, "0" * 16)
    # 不正な値は保存しない（single の正解が選択肢にない → 警告になり採点対象外）
    t2, n2 = content_edit.edit_exercise(path, c, "ho1", {"questions": {"q1": {"answer": "Z"}}}, h)
    assert not n2.exercise("ho1").questions[0].gradable
    bk = content_edit.write_atomic(path, text, tmp_path / "bk", "x")
    assert bk.exists() and path.read_text(encoding="utf-8") == text


def test_content_edit_api(admin):
    r = admin.get("/admin/content/osint-basic-v2/edit/ho1")
    assert r.status_code == 200 and "編集：" in r.text and "変更点を確認" in r.text
    h = re.search(r'data-hash="(\w+)"', r.text).group(1)
    r = admin.post("/api/a/content/osint-basic-v2/ho1", headers=H,
                   json={"base_hash": h, "dry_run": True, "data": {"questions": {"q1": {"explanation": "テスト"}}}})
    assert r.json()["ok"] and r.json()["changed"] and "+" in r.json()["diff"]
    assert admin.get("/admin/content/osint-basic-v2/download").text.startswith("#")
    # 記述式（long）にも別解の欄があり、保存できる（表示のみ）
    r = admin.get("/admin/content/osint-advanced/edit/ch6-4")
    assert r.text.count('name="accept"') == 4
    h = re.search(r'data-hash="(\w+)"', r.text).group(1)
    r = admin.post("/api/a/content/osint-advanced/ch6-4", headers=H,
                   json={"base_hash": h, "dry_run": True, "data": {"questions": {"q1": {"accept": ["Malicious", ""]}}}}).json()
    assert r["ok"] and r["changed"] and "+        accept:" in r["diff"] and "- Malicious" in r["diff"]


def test_pattern():
    c = parse_course({"course": "t", "exercises": [{"id": "e", "kind": "mini", "questions": [
        {"id": "q", "type": "short", "prompt": "p", "answer": "a.dns.jp 〜 h.dns.jp のいずれか",
         "pattern": [r"[a-h]\.dns\.jp", r"(dara|toby)\.ns\.cloudflare\.com(,(dara|toby)\.ns\.cloudflare\.com)?"],
         "auto_grade": True},
        {"id": "bad", "type": "short", "prompt": "p", "pattern": "([", "auto_grade": True}]}]})
    q, bad = c.exercises[0].questions
    assert q.gradable and grade(q, "C.DNS.JP.") and grade(q, "ｈ.dns.jp") and not grade(q, "i.dns.jp")
    assert grade(q, "dara.ns.cloudflare.com, toby.ns.cloudflare.com") and not grade(q, "x.dns.jp")
    assert not bad.gradable and any("正規表現" in w for w in c.warnings)


def test_grade_test_api(admin):
    r = admin.post("/api/a/grade-test", headers=H, json={"answer": "x", "pattern": [r"[a-h]\.dns\.jp"],
                                                        "value": "B.dns.jp"}).json()
    assert r["correct"] and "正規表現" in r["by"] and r["pattern"] == r"[a-h]\.dns\.jp"
    assert admin.post("/api/a/grade-test", headers=H, json={"pattern": ["(["], "value": "a"}).json()["errors"]


def test_items_multiline():
    c = parse_course({"course": "t", "exercises": [{"id": "e", "kind": "mini", "questions": [
        {"id": "q", "type": "short", "prompt": "p", "answer": "emerson.ns.cloudflare.com, poppy.ns.cloudflare.com",
         "items": True, "auto_grade": True},
        {"id": "r", "type": "short", "prompt": "p", "multiline": True, "auto_grade": True,
         "pattern": r"((dara|toby)\.ns\.cloudflare\.com[,、]?){1,2}"}]}]})
    q, r = c.exercises[0].questions
    assert q.public()["multiline"] and r.public()["multiline"]
    assert grade(q, "poppy.ns.cloudflare.com\nEmerson.ns.cloudflare.com.")
    assert grade(q, "emerson.ns.cloudflare.com、poppy.ns.cloudflare.com")
    assert grade(q, "emerson.ns.cloudflare.com poppy.ns.cloudflare.com")
    assert not grade(q, "emerson.ns.cloudflare.com")
    assert not grade(q, "emerson.ns.cloudflare.com\npoppy.ns.cloudflare.com\nx.example")
    assert grade(r, "toby.ns.cloudflare.com\ndara.ns.cloudflare.com") and grade(r, "dara.ns.cloudflare.com")


def test_content_edit_pattern_quoting(tmp_path):
    """? や [ を含む正規表現を画面から保存しても、YAML が壊れない（フロー形式の中でも）。"""
    import shutil

    import yaml

    from app import content_edit
    path = tmp_path / "osint-basic-v2.yaml"
    shutil.copy(ROOT / "content" / "osint-basic-v2.yaml", path)
    c = parse_course(yaml.safe_load(path.read_text(encoding="utf-8")), path.name)
    pat = r"(?=.*a\.b)(?=.*[,、]?c).*"
    text, new = content_edit.edit_exercise(path, c, "ch1-3", {"questions": {"q3": {"pattern": [pat]}}}, None)
    assert new.exercise("ch1-3").question("q3").pattern == [pat]


def test_content_create_upload_and_event_delete(admin, tmp_path, monkeypatch):
    """解答フォームの新規作成（ひな形・複製）、YAML のアップロード、開催回一覧からの削除。"""
    import shutil

    import app.main as m
    for f in ["_template.yaml", "osint-basic-v2.yaml"]:
        shutil.copy(ROOT / "content" / f, tmp_path / f)
    monkeypatch.setattr(m, "CONTENT_DIR", tmp_path)
    monkeypatch.setattr(store, "dir", tmp_path)
    store.reload()
    try:
        assert "ひな形から作る" in admin.get("/admin/content/new").text
        # ひな形から：ID と名前だけ変わり、コメントは残る
        r = admin.post("/admin/content/new", data={"course": "phish-27", "title": "フィッシング研修", "source": "_template.yaml",
                                                   "version": "2027-01", "order": "50"})
        assert r.url.path == "/admin/content/phish-27"
        text = (tmp_path / "phish-27.yaml").read_text(encoding="utf-8")
        assert "course: phish-27" in text and "title: フィッシング研修" in text and text.startswith("# 新しいトレーニングのひな形")
        assert store.get("phish-27").title == "フィッシング研修" and store.get("phish-27").order == 50
        # 同じ ID・不正な ID は作らない
        assert "すでにあります" in admin.post("/admin/content/new", data={"course": "phish-27", "title": "x"}).text
        assert "英数字" in admin.post("/admin/content/new", data={"course": "日本語", "title": "x"}).text
        # 既存講座の複製
        admin.post("/admin/content/new", data={"course": "basic-copy", "title": "基礎（複製）", "source": "osint-basic-v2.yaml"})
        assert len(store.get("basic-copy").exercises) == len(store.get("osint-basic-v2").exercises)

        # アップロード：新規 → 同じ ID は上書きのチェックがあるときだけ → 壊れた YAML・正規表現は保存しない
        up = text.replace("course: phish-27", "course: upl").replace("title: フィッシング研修", "title: アップロード研修")
        r = admin.post("/admin/content/upload", files={"file": ("upl.yaml", up.encode("utf-8-sig"), "application/x-yaml")})
        assert r.url.path == "/admin/content/upl" and store.get("upl").title == "アップロード研修"
        up2 = up.replace("title: アップロード研修", "title: 改訂版")
        assert "すでにあります" in admin.post("/admin/content/upload", files={"file": ("a.yaml", up2.encode())}).text
        r = admin.post("/admin/content/upload", files={"file": ("a.yaml", up2.encode())}, data={"overwrite": "1"})
        assert store.get("upl").title == "改訂版" and not (tmp_path / "a.yaml").exists()
        assert "YAML として読めません" in admin.post("/admin/content/upload", files={"file": ("b.yaml", b"course: [x\n")}).text
        bad = up.replace("course: upl", "course: bad-re").replace("answer: MFA", "answer: MFA\n        pattern: ['(']")
        assert "正規表現" in admin.post("/admin/content/upload", files={"file": ("c.yaml", bad.encode())}).text
        assert not (tmp_path / "bad-re.yaml").exists()
        assert "UTF-8" in admin.post("/admin/content/upload", files={"file": ("d.yaml", "course: あ".encode("cp932"))}).text
        assert ".yaml" in admin.post("/admin/content/upload", files={"file": ("e.txt", b"x")}).text

        # 開催回一覧からの削除：名前が違えば一覧に戻って残る、一致すれば削除
        r = admin.post("/admin/events", data={"name": "消す回", "courses": ["upl"]})
        eid = int(re.search(r"/admin/events/(\d+)", str(r.url)).group(1))
        assert 'class="sub small del-ev"' in admin.get("/admin").text
        r = admin.post(f"/admin/events/{eid}/delete", data={"confirm": "違う", "back": "list"})
        assert r.url.path == "/admin" and admin.get(f"/admin/events/{eid}").status_code == 200
        r = admin.post(f"/admin/events/{eid}/delete", data={"confirm": "消す回", "back": "list"})
        assert r.url.path == "/admin" and admin.get(f"/admin/events/{eid}").status_code == 404
    finally:
        monkeypatch.undo()
        store.reload()


def test_help_and_demo():
    """受講者向けの使い方と操作体験：ログイン不要、体験の設問は開催回の講座に出ない、採点は本番と同じ判定で何も記録しない。"""
    c = TestClient(app)
    assert "解答フォームの使い方" in c.get("/help").text
    html = c.get("/demo").text
    assert 'data-demo="1"' in html and "/static/demo.js" in html and "/p/download" not in html
    assert 'href="/demo"' in c.get("/").text
    course = c.get("/api/demo/course").json()
    assert [e["id"] for e in course["exercises"]] == ["try1", "try2", "try3"] and not store.get("demo")
    assert "answer" not in str(course["exercises"][0]["questions"])
    q2 = course["exercises"][2]["questions"][1]
    assert [c["label"] for c in q2["columns"]] == ["サービス名", "多要素認証の設定"]
    assert c.post("/api/demo/grade", json={"exercise_id": "try2", "values": {}}).status_code == 400  # CSRF ヘッダなし
    r = c.post("/api/demo/grade", json={"exercise_id": "try2", "values": {"q1": "Example[.]COM", "q2": "りんご\nバナナ"}},
               headers=H).json()
    assert (r["status"], r["score"], r["total"]) == ("correct", 2, 2) and r["feedback"]["q1"]["correct"] is True
    r = c.post("/api/demo/grade", json={"exercise_id": "try1", "values": {"q1": "A", "q2": ["入力の自動保存"]}}, headers=H).json()
    assert (r["status"], r["score"]) == ("wrong", 0) and r["feedback"]["q1"]["answer_text"]
    assert c.post("/api/demo/grade", json={"exercise_id": "nope", "values": {}}, headers=H).status_code == 400
    assert c.get("/api/p/state").status_code == 401  # 体験ページを開いても受講者としてはログインしない


def test_answers_pdf(admin):
    """受講者に配る解答・解説の PDF：講師向けの情報を入れない、範囲・種類で絞る。"""
    r = admin.post("/admin/events", data={"name": "PDF回", "courses": ["osint-basic-v2"]})
    eid = int(re.search(r"/admin/events/(\d+)", str(r.url)).group(1))
    page = admin.get(f"/admin/answers-pdf?ev={eid}").text
    assert "受講者に配る解答・解説の PDF" in page and "解答を公開した演習だけ" in page
    assert 'value="visible" checked' in page
    c = store.get("osint-basic-v2")
    base = f"/admin/answers.pdf?ev={eid}&course=osint-basic-v2&context=1&explanation=1&accept=1&html=1"
    h = admin.get(base + "&scope=all&kinds=mini").text
    mini = [e for e in c.exercises if e.kind == "mini"]
    assert all(e.title in h for e in mini) and not any(e.title in h for e in c.exercises if e.kind != "mini")
    assert "講師メモ" not in h and "正規表現" not in h and "講座前に確認" not in h
    assert "解説" in h and f"{len(mini)} 演習" in h
    # 範囲「解答を公開した演習だけ」：公開していなければ対象なし
    r = admin.get(base + "&scope=revealed")
    assert r.url.path == "/admin/answers-pdf" and "当てはまる演習がありません" in r.text
    admin.post(f"/api/a/events/{eid}/ex/osint-basic-v2/ho1/state", json={"revealed": True}, headers=H)
    h = admin.get(base + "&scope=revealed").text
    assert "ハンズオン1" in h and "ミニ演習：" not in h
    # 別解・解説を外せる
    h2 = admin.get(f"/admin/answers.pdf?ev={eid}&course=osint-basic-v2&scope=all&html=1").text
    assert "lab ex" not in h2 and "lab alt" not in h2 and 'class="ctx"' not in h2
    try:
        import weasyprint  # noqa: F401
    except (ImportError, OSError):
        return
    r = admin.get(f"/admin/answers.pdf?ev={eid}&course=osint-basic-v2&scope=revealed&explanation=1")
    assert r.headers["content-type"] == "application/pdf" and r.content[:5] == b"%PDF-"


def test_input_hint():
    from pathlib import Path
    from app.content import ITEMS_HINT, ContentStore, grade
    st = ContentStore(Path("content"))
    if not st.courses:
        st.reload()

    def q(course, ex, qid):
        e = next(e for e in st.courses[course].exercises if e.id == ex)
        return next(x for x in e.questions if x.id == qid)

    assert "カンマ" in q("osint-advanced", "ch6-1", "q4").public()["input_hint"]
    ns = q("osint-basic", "ch1-3", "q2")  # items は未設定でも標準の文
    assert ns.public()["input_hint"] == ITEMS_HINT
    for sep in (", ", " ", "\n", "、"):
        assert grade(ns, sep.join(["poppy.ns.cloudflare.com", "emerson.ns.cloudflare.com"])) is True
    assert "input_hint" not in q("osint-advanced", "ch1-1", "q3").public()
    # 案内の例をそのまま入れても正解にならない（答えが漏れていない）
    for c in st.courses.values():
        for e in c.exercises:
            for x in e.questions:
                if "例：" in x.input_hint:
                    assert grade(x, x.input_hint.split("例：")[1]) is not True


FIELD_ANSWERS = {  # 講座, 演習, 設問 → 正解になる回答
    ("osint-advanced", "ch4-1", "q1"): {"ip": "144.217.254.3, 144.217.74.156", "org": "OVH SAS"},
    ("osint-advanced", "ch4-1", "q3"): {"change": "Cloudflareへ移行", "reason": "DDoS 対策"},
    ("osint-advanced", "ch3-1", "q2"): {"region": "Japan", "org": "GMO Internet Group"},
    ("osint-advanced", "ch3-2", "q1"): {"ip": "160.16.200.77", "region": "JP"},
    ("osint-advanced", "ch3-2", "q4"): {"group": "SaltTyphoon", "period": "2024年"},
    ("osint-advanced", "ch1-1", "q1"): {"org": "EyeSecurity", "date": "2025/7/19"},
    ("osint-advanced", "ch1-1", "q2"): {"cvss": "9.8", "product": "Microsoft SharePoint Server 2019,2016,サブスクリプション エディション"},
    ("osint-advanced", "ch1-2", "q3"): {"route": "ＶＰＮ機器", "rate": "18件"},
    ("osint-advanced", "ch1-3", "q1"): {"product": "FortiGate", "screen": "SSL VPN"},
    ("osint-basic", "ch2", "q1"): {"from": "from-addr@armoris.jp", "to": "to-addr[@]yahoo.co.jp".replace("[@]", "@")},
    ("osint-basic", "ch2", "q4"): {"ip": "121.2.168[.]222", "ptr": "p7902a8de.tokynt01.ap.so-net.ne.jp."},
    ("osint-basic", "ho4-1", "q1"): {"mail": "Amazon.kazu.break@pivq.com", "domain": "pivq[.]com"},
    ("osint-basic", "ho4-1", "q3"): {"org": "TASCOM", "country": "BR"},
    ("osint-basic", "ho4-2", "q1"): {"mail": "notice.mojiwd@service.ftgyvyy.cn", "domain": "service.ftgyvyy.cn"},
    ("osint-basic-v2", "ho2", "q1"): {"date": "2024/6/9", "org": "KADOKAWA"},
    ("osint-basic-v2", "ch1-3", "q1"): {"created": "2019/12/19", "expires": "2026年12月31日"},
    ("osint-basic-v2", "ch2", "q1"): {"from": "from-addr@armoris.jp", "to": "to-addr@yahoo.co.jp"},
    ("osint-basic-v2", "ch2", "q4"): {"ip": "121.2.168.222", "ptr": "p7902a8de.tokynt01.ap.so-net.ne.jp"},
    ("osint-basic-v2", "ho4-1", "q3"): {"org": "TASCOM TELECOMUNICACOES LTDA", "country": "ブラジル"},
    ("osint-basic-v2", "final-1", "q4"): {"domain": "drive.google.com"},
}


def test_fields_content():
    """項目ごとに欄を分けた設問：答えの例・表記の揺れで正解、欄が1つでも違う・空なら不正解。"""
    store.reload()
    found = {(c.id, e.id, q.id): q for c in store.courses.values() for e in c.exercises for q in e.questions
             if q.type == "fields"}
    assert len(found) == 25 and {k for k, q in found.items() if q.gradable} == set(FIELD_ANSWERS)
    for k, good in FIELD_ANSWERS.items():
        q = found[k]
        assert grade(q, good) is True, k
        assert grade(q, {f.id: f.answer for f in q.fields}) is True, k  # 画面に出す答えそのもの
        for f in q.fields:
            if f.gradable:
                assert grade(q, {**good, f.id: "xxx"}) is False and grade(q, {**good, f.id: ""}) is False, (k, f.id)
        assert "answer" not in str(q.public()) and "pattern" not in str(q.public())


def test_fields_flow(admin):
    r = admin.post("/admin/events", data={"name": "項目別", "courses": ["osint-advanced"], "default_visible": "1"})
    eid = int(re.search(r"/admin/events/(\d+)", str(r.url)).group(1))
    admin.post(f"/admin/events/{eid}/participants", data={"lines": "fld01"})
    p = TestClient(app)
    p.post("/login", data={"user_id": "fld01"})
    url = "/api/p/ex/osint-advanced/ch1-1"
    ex = p.get(url).json()
    assert [f["label"] for f in ex["questions"][0]["fields"]] == ["組織名", "報告日"] and ex["feedback"] is None
    assert "Eye" not in str(ex["questions"])
    vals = {"q1": {"org": "Eye Security", "date": "2025/7/20", "bogus": "x"}, "q2": {"cvss": "9.8", "product": " "}}
    p.put(url, json={"values": vals, "submit": True}, headers=H)
    assert p.get(url).json()["values"] == {"q1": {"org": "Eye Security", "date": "2025/7/20"}, "q2": {"cvss": "9.8"}}
    s = admin.get(f"/api/a/events/{eid}/ex/osint-advanced/ch1-1").json()["questions"]
    assert [(f["correct"], f["graded"]) for f in s[0]["fields"]] == [(1, 1), (0, 1)]
    assert s[0]["fields"][1]["top"] == [{"text": "2025/7/20", "count": 1}] and s[0]["correct"] == 0
    assert [(f["correct"], f["graded"]) for f in s[1]["fields"]] == [(1, 1), (0, 1)] and s[1]["texts"][0]["text"] == "CVSS スコア：9.8\n影響を受ける製品：（未入力）"
    pid = s[0]["texts"][0]["participant_id"]
    page = admin.get(f"/admin/events/{eid}/participants/{pid}").text
    assert '<b class="fm ok">○</b> 組織名：Eye Security' in page and '<b class="fm ng">×</b> 報告日：2025/7/20' in page
    assert "組織名：Eye Security" in admin.get(f"/admin/events/{eid}/export.csv").text
    admin.post(f"/api/a/events/{eid}/ex/osint-advanced/ch1-1/state", json={"revealed": True}, headers=H)
    fb = p.get(url).json()["feedback"]
    assert fb["q1"]["correct"] is False and fb["q1"]["fields"] == {"org": True, "date": False}
    assert fb["q1"]["answer_text"].startswith("組織名：Eye Security") and fb["q2"]["fields"] == {"cvss": True, "product": False}
    assert "報告日：2025年7月18日" in p.get("/p/download").text
    # 講師が ○ にしたら設問は正解。欄ごとの × は出さない
    admin.post(f"/api/a/events/{eid}/manual", headers=H, json={"participant_id": pid, "course": "osint-advanced",
                                                              "exercise_id": "ch1-1", "question_id": "q1", "value": 1})
    fb = p.get(url).json()["feedback"]["q1"]
    assert fb["correct"] is True and fb["fields"] is None
    # 欄に分ける前の文字列の回答が残っていても、画面・出力が壊れない
    from app.main import db as _db
    _db.x("UPDATE answers SET value='\"Eye Security, 2025/7/18\"', manual_correct=NULL WHERE participant_id=? AND question_id='q1'", (pid,))
    assert p.get(url).json()["feedback"]["q1"]["correct"] is False
    for u in [f"/admin/events/{eid}/participants/{pid}", f"/api/a/events/{eid}/ex/osint-advanced/ch1-1",
              f"/admin/events/{eid}/export.csv", "/admin/content/osint-advanced", "/admin/content/osint-advanced/key.md",
              "/admin/content/osint-advanced/edit/ch1-1"]:
        r = admin.get(u)
        assert r.status_code == 200, u
    admin.post(f"/admin/events/{eid}/delete", data={"confirm": "項目別"})


def test_fields_edit_and_errors(tmp_path):
    import shutil

    import yaml

    from app import answer_pdf, content_edit
    from app.content import ContentError
    path = tmp_path / "osint-advanced.yaml"
    shutil.copy(ROOT / "content" / path.name, path)
    c = parse_course(yaml.safe_load(path.read_text(encoding="utf-8")), path.name)
    q = c.exercise("ch1-1").questions[0]
    v = answer_pdf.question_view(q, True)
    assert v["rows"][1] == ("報告日", "2025年7月18日")
    # 画面から送る形で、変更なしなら差分なし
    same = {f.id: {"label": f.prompt, "answer": f.answer, "accept": f.accept, "pattern": f.pattern,
                   "input_hint": f.input_hint, "items": f.items, "auto_grade": True} for f in q.fields}
    y1, _ = content_edit.edit_exercise(path, c, "ch1-1", {}, None)
    y2, _ = content_edit.edit_exercise(path, c, "ch1-1", {"questions": {"q1": {"fields": same}}}, None)
    assert y1 == y2
    same["org"].update(label="報告した組織", accept=["アイ・セキュリティ"])
    same["date"].update(pattern=[r"2025.*(?:18|19)"], auto_grade=False)
    _, new = content_edit.edit_exercise(path, c, "ch1-1", {"questions": {"q1": {"fields": same}}}, None)
    a, b = new.exercise("ch1-1").questions[0].fields
    assert a.prompt == "報告した組織" and a.accept == ["アイ・セキュリティ"] and a.gradable
    assert b.pattern == [r"2025.*(?:18|19)"] and not b.gradable
    for bad in [None, [{"id": "a", "label": "A"}], [{"id": "a", "label": "A"}, {"id": "a", "label": "B"}],
                [{"id": "a"}, {"id": "b", "label": "B"}]]:
        with pytest.raises(ContentError):
            parse_course({"course": "x", "exercises": [{"id": "e", "kind": "mini", "questions": [
                {"id": "q", "type": "fields", "prompt": "p", "fields": bad}]}]})


def test_ch1_1_auto_grade():
    """実践 ch1-1 Q2 の製品・Q4 の時期：表記の揺れと誤答。"""
    store.reload()
    e = store.courses["osint-advanced"].exercise("ch1-1")
    cvss, prod = e.question("q2").fields
    q4 = e.question("q4")
    S = "Microsoft SharePoint Server "
    for q, ok, ng in [
        (cvss, ["9.8", "CVSS v3.1: 9.8 (Critical)", "９．８"], ["9.80001", "19.8", "9", "8.8"]),
        (prod, [f"{S}2016, {S}2019, {S}Subscription Edition", "SharePoint Server SE、2019、2016",
                "オンプレミスの SharePoint Server（Subscription Edition、2019、2016）※SharePoint Online は影響なし"],
         [f"{S}2019,{S}2016", "SharePoint Server", "2016, 2019, Subscription Edition, SharePoint Online"]),
        (q4, ["2025/07/21", "2025-07-21", "2025年7月21日頃", "7/21", "20250721", "July 21, 2025", "21st July 2025", "2025年7月下旬"],
         ["2025/7/20", "2025年7月", "2025/7/2", "2024/7/21", "2025/7/211"])]:
        for a in ok:
            assert grade(q, a) is True, a
        for a in ng:
            assert grade(q, a) is False, a


def test_explanation_has_no_instructor_notes():
    """解説は受講者に表示されるので、講師向けの「講座前に確認」を書かない（講師メモ note に書く）。"""
    for c in store.courses.values():
        for e in c.exercises:
            for q in e.questions:
                assert not re.search("講座前|受講者", q.explanation), (c.id, e.id, q.id)


def test_ch1_2_count():
    """実践 ch1-2 Q3 の件数：令和8年上半期の値だけを正解にする。"""
    store.reload()
    f = store.courses["osint-advanced"].exercise("ch1-2").question("q3").fields[1]
    for a in ["18", "１８件", "36件中18件", "18件（50%）"]:
        assert grade(f, a) is True, a
    for a in ["61", "61件", "293件", "36件", "50件", "50%", "18%", "66%"]:
        assert grade(f, a) is False, a


def test_ch1_2_url():
    store.reload()
    q = store.courses["osint-advanced"].exercise("ch1-2").question("q1")
    b = "https://www.npa.go.jp/publications/statistics/cybersecurity/"
    for a in [b + "data/R8kami/R08_kami_cyber_jousei.pdf", b + "data/R8kami/R08_kami_cyber_jousei.pdf#page=5", b,
              b + "index.html", "www.npa.go.jp/publications/statistics/cybersecurity/"]:
        assert grade(q, a) is True, a
    for a in [b + "data/R7/R07_cyber_jousei.pdf", "https://www.npa.go.jp/", "https://example.com/R08_kami_cyber_jousei.pdf"]:
        assert grade(q, a) is False, a


def test_not_graded_feedback(admin):
    """自動採点しない設問：○／× なし・採点待ちの区別が受講者に届く。"""
    r = admin.post("/admin/events", data={"name": "対象外", "courses": ["osint-advanced"], "default_visible": "1"})
    eid = int(re.search(r"/admin/events/(\d+)", str(r.url)).group(1))
    admin.post(f"/admin/events/{eid}/participants", data={"lines": "ng01"})
    p = TestClient(app)
    p.post("/login", data={"user_id": "ng01"})
    url = "/api/p/ex/osint-advanced/ho4"
    p.put(url, json={"values": {"q1": "北朝鮮"}, "submit": True}, headers=H)
    admin.post("/api/a/review", json={"course": "osint-advanced", "exercise_id": "ho4", "question_ids": ["q1"], "value": True}, headers=H)
    admin.post(f"/api/a/events/{eid}/ex/osint-advanced/ho4/state", json={"revealed": True}, headers=H)
    d = p.get(url).json()
    assert not d["questions"][0]["graded"] and d["feedback"]["q1"]["correct"] is None
    assert d["feedback"]["q1"]["pending"] is True and d["feedback"]["q2"]["pending"] is False  # q2 は未回答
    assert "自動採点の対象外" in p.get("/p/download").text
    admin.post("/api/a/review", json={"course": "osint-advanced", "exercise_id": "ho4", "value": None}, headers=H)
    assert p.get(url).json()["feedback"]["q1"]["pending"] is False
    admin.post(f"/admin/events/{eid}/delete", data={"confirm": "対象外"})


def test_ch1_3_loose():
    """実践 ch1-3 Q1：軽い打ち間違い・カタカナは正解、別の製品・別の画面は不正解。"""
    store.reload()
    prod, screen = store.courses["osint-advanced"].exercise("ch1-3").question("q1").fields
    for f, ok, ng in [
        (prod, ["Foritgate", "FortiGate", "Forti Gate", "fotigate", "Fortgate", "FortiOS", "フォーティゲート", "ﾌｫｰﾃｨｹﾞｰﾄ"],
         ["Pulse Secure", "Palo Alto GlobalProtect", "Cisco ASA", "SonicWall", "Citrix"]),
        (screen, ["SSL-VPN Portal", "SSLVPN", "VPN のログイン画面", "リモートアクセス", "Remote Access portal"],
         ["管理画面", "ログイン画面", "メール"])]:
        for a in ok:
            assert grade(f, a) is True, a
        for a in ng:
            assert grade(f, a) is False, a


def test_refang():
    """マスクの書き方の違い・かっこの打ち間違いをそろえる。"""
    store.reload()
    q = store.courses["osint-advanced"].exercise("ch2-1").question("q6")
    for a in ["http[:]//news-medias[.:ru/report.exe", "hxxp://news-medias[.]ru/report.exe", "http://news-medias.ru/report.exe",
              "h**p://news-medias{.}ru/report[.]exe", "hxxp[://]news-medias[dot]ru/report.exe", "http[://news-medias[.ru/report.exe",
              "http:]//news-medias.]ru/report.exe", "hxxp[:]//news-medias(.)ru/report.exe", "http[:]//news-medias[ . ]ru/report.exe"]:
        assert grade(q, a) is True, a
    for a in ["http://news-media.ru/report.exe", "http://news-medias[.]com/report.exe", "news-medias"]:
        assert grade(q, a) is False, a
    assert normalize("user[at]example[.]com") == normalize("user(@)example.com") == "user@example.com"
    assert normalize("Foxmail 6, 13, 102, 15 [cn]") == "foxmail6,13,102,15[cn]"
    assert normalize("[::1]") == "[::1]" and normalize("C:\\n23qtiHmE.README.txt") == "c:\\n23qtihme.readme.txt"


def test_soft_miss(admin):
    """受講者には、文字の不一致・未回答を「不正解」と出さない。講師の集計と、選択式の誤答・講師の × は変えない。"""
    r = admin.post("/admin/events", data={"name": "不一致", "courses": ["osint-advanced"], "default_visible": "1"})
    eid = int(re.search(r"/admin/events/(\d+)", str(r.url)).group(1))
    admin.post(f"/admin/events/{eid}/participants", data={"lines": "sm01"})
    p = TestClient(app)
    p.post("/login", data={"user_id": "sm01"})
    def go(ex, vals):
        u = f"/api/p/ex/osint-advanced/{ex}"
        p.put(u, json={"values": vals, "submit": True}, headers=H)
        assert p.get(u).json()["status"] == "submitted"  # 公開前は正誤を出さない
        admin.post(f"/api/a/events/{eid}/ex/osint-advanced/{ex}/state", json={"revealed": True}, headers=H)
        return p.get(u).json()
    d = go("ch1-1", {"q1": {"org": "Eye Security", "date": "x"}, "q3": "2025/7/2"})
    assert d["status"] == "checked" and d["score"] == 0
    assert {k: v["soft"] for k, v in d["feedback"].items()} == {"q1": "unmatched", "q2": "unanswered", "q3": "unmatched", "q4": "unanswered"}
    item = next(e for e in p.get("/api/p/state").json()["courses"][0]["exercises"] if e["id"] == "ch1-1")
    assert (item["status"], item["label"]) == ("checked", "確認済み")
    row = admin.get(f"/api/a/events/{eid}/board?course=osint-advanced").json()["rows"][0]
    assert row["cells"]["ch1-1"]["status"] == "wrong"
    html = p.get("/p/download").text
    assert "一致しませんでした" in html and "class='ng'" not in html
    # 講師が × を付けたら不正解
    admin.post(f"/api/a/events/{eid}/manual", headers=H, json={"participant_id": row["participant_id"] if "participant_id" in row else row["id"],
                                                              "course": "osint-advanced", "exercise_id": "ch1-1", "question_id": "q3", "value": 0})
    d = p.get("/api/p/ex/osint-advanced/ch1-1").json()
    assert d["status"] == "wrong" and d["feedback"]["q3"]["soft"] == ""
    # 選択式の誤答は不正解
    d = go("ho2", {"q1": "B"})
    assert d["status"] == "wrong" and d["feedback"]["q1"]["correct"] is False and d["feedback"]["q1"]["soft"] == ""
    admin.post(f"/admin/events/{eid}/delete", data={"confirm": "不一致"})


def test_revealed_without_submit(admin):
    """提出しないまま解答が公開されたら、受講者の画面では「入力中」のままにせず採点結果を出す。"""
    store.reload()
    r = admin.post("/admin/events", data={"name": "未提出公開", "courses": ["osint-advanced"], "default_visible": "1"})
    eid = int(re.search(r"/admin/events/(\d+)", str(r.url)).group(1))
    admin.post(f"/admin/events/{eid}/participants", data={"lines": "ns01"})
    p = TestClient(app)
    p.post("/login", data={"user_id": "ns01"})
    def item(ex):
        return next(e for e in p.get("/api/p/state").json()["courses"][0]["exercises"] if e["id"] == ex)
    def reveal(ex, v):
        admin.post(f"/api/a/events/{eid}/ex/osint-advanced/{ex}/state", json={"revealed": v}, headers=H)
    u = "/api/p/ex/osint-advanced/ch1-1"
    p.put(u, json={"values": {"q3": "2025年7月20日"}, "submit": False}, headers=H)
    p.put("/api/p/ex/osint-advanced/ch1-2", json={"values": {"q2": ""}, "submit": False}, headers=H)
    assert item("ch1-1")["status"] == "draft"
    reveal("ch1-1", True); reveal("ch1-2", True)
    x, d = item("ch1-1"), p.get(u).json()
    assert x["status"] == d["status"] == "partial" and x["score"] == 1 and d["submitted"] is False
    assert item("ch1-2")["status"] == "none"  # 空のまま公開されたもの
    assert "入力中" not in p.get("/p/download").text
    # 採点対象の設問がない演習は「提出済」と書かない
    p.put("/api/p/ex/osint-advanced/ho4", json={"values": {"q1": "x", "q2": {"1件目": {"ファイル名": "a.lnk"}}}, "submit": False}, headers=H)
    reveal("ho4", True)
    assert item("ho4")["label"] == "解答公開" and "提出済" not in p.get("/p/download").text
    # 講師の画面では未提出と分かる。公開を取り消せば続きを書いて提出できる
    row = admin.get(f"/api/a/events/{eid}/board?course=osint-advanced").json()["rows"][0]
    assert row["cells"]["ch1-1"]["status"] == "draft"
    reveal("ch1-1", False)
    assert item("ch1-1")["status"] == "draft"
    assert p.put(u, json={"values": {}, "submit": True}, headers=H).status_code == 200
    admin.post(f"/admin/events/{eid}/delete", data={"confirm": "未提出公開"})


def test_filename_review(admin):
    """「登録時のファイル名」は要採点：講師が付けるまで採点待ち、付けたら正誤に反映。"""
    store.reload()
    c = store.courses["osint-advanced"]
    for ex, q in [("ch2-1", "q5"), ("ch2-2", "q3"), ("ch2-3", "q2")]:
        x = c.exercise(ex).question(q)
        assert x.prompt == "登録時のファイル名" and x.review and not x.gradable
    r = admin.post("/admin/events", data={"name": "要採点", "courses": ["osint-advanced"], "default_visible": "1"})
    eid = int(re.search(r"/admin/events/(\d+)", str(r.url)).group(1))
    admin.post(f"/admin/events/{eid}/participants", data={"lines": "rv01"})
    p = TestClient(app)
    p.post("/login", data={"user_id": "rv01"})
    u, a = "/api/p/ex/osint-advanced/ch2-1", f"/api/a/events/{eid}/ex/osint-advanced/ch2-1"
    p.put(u, json={"values": {"q5": "ntdll.dll,2.js"}, "submit": True}, headers=H)
    admin.post(a + "/state", json={"revealed": True}, headers=H)
    assert p.get(u).json()["feedback"]["q5"]["pending"] is True
    s = admin.get(a).json()
    assert s["pending"] == 1
    pid = next(q for q in s["questions"] if q["id"] == "q5")["texts"][0]["participant_id"]
    admin.post(f"/api/a/events/{eid}/manual", headers=H, json={"participant_id": pid, "course": "osint-advanced",
                                                              "exercise_id": "ch2-1", "question_id": "q5", "value": 1})
    fb = p.get(u).json()["feedback"]["q5"]
    assert fb["correct"] is True and not fb["pending"] and admin.get(a).json()["pending"] == 0
    admin.post(f"/admin/events/{eid}/delete", data={"confirm": "要採点"})


def test_ch3_otx():
    """実践 ch3-1・ch3-2（2026-12-23 差し替え）の判定。"""
    store.reload()
    c = store.courses["osint-advanced"]
    a, b = c.exercise("ch3-1"), c.exercise("ch3-2")
    assert "sweet-iki-4263.holy[.]jp" in a.context and "dateupdata[.]com" in b.context
    for x, v, want in [
        (a.question("q1"), "118.27.125.235", True), (a.question("q1"), "118.27.125.23", False),
        (a.question("q2"), {"region": "JP", "org": "GMO Internet Group"}, True), (a.question("q2"), {"region": "日本", "org": "さくら"}, False),
        (a.question("q3"), "dns2.lolipop.jp\nsv.madame.jp", True), (a.question("q3"), "dns2.lolipop.jp", False),
        (a.question("q5"), "Kimsuky、APT37", True), (a.question("q5"), "BlackTech", False),
        (b.question("q1"), {"ip": "160.16.200[.]77", "region": "Japan"}, True), (b.question("q1"), {"ip": "160.16.200.7", "region": "Japan"}, False),
        (b.question("q3"), "NS1.VALUE-DOMAIN.COM, NS2.VALUE-DOMAIN.COM", True), (b.question("q3"), "ns1.changeip.com", False),
        (b.question("q4"), {"group": "Salt Typhoon", "period": "2024"}, True), (b.question("q4"), {"group": "GhostEmperor"}, True),
        (b.question("q4"), {"group": "BlackTech", "period": "2025/03"}, False)]:
        assert grade(x, v) is want, (x.id, v)
    assert b.question("q2").review and not b.question("q2").gradable


def test_ch4_1_robtex():
    """実践 ch4-1（Robtex に差し替え）：判定と、設問に Q4 の答え（WannaCry）を出さないこと。"""
    store.reload()
    e = store.courses["osint-advanced"].exercise("ch4-1")
    ip, org = e.question("q1").fields
    assert grade(ip, "79.137.66[.]14") is True and grade(ip, "144.217.254.90") is False and grade(ip, "144.217.254.33") is False
    assert grade(org, "ovh hosting, inc.") is True and grade(org, "Cloudflare") is False
    ch = e.question("q3").fields[0]
    assert grade(ch, "104.17.38.137 など") is True and grade(ch, "AWS") is False
    assert "wannacry" not in (e.title + e.context + "".join(str(q.public()) for q in e.questions)).lower()


def test_ch5_shodan():
    """実践 ch5-1・ch5-2（Shodan）の判定。"""
    store.reload()
    c = store.courses["osint-advanced"]
    for ex, q, ok, ng in [
        ("ch5-1", "q1", ["80,3389", "HTTP 80, RDP 3389", "3389/TCP\n80/TCP"], ["80", "3389", "8080,3389"]),
        ("ch5-1", "q2", ["Windows Server 2022", "windows server 2022 standard", "10.0.20348"], ["Windows Server 2019"]),
        ("ch5-1", "q3", ["WIN-KU81Q66GR01", "win-ku81q66gr01"], ["WIN-8071DNL45PI"]),
        ("ch5-1", "q4", ["Administrator"], ["admin"]),
        ("ch5-2", "q1", ["22,80,443", "SSH 22, HTTP 80, HTTPS 443"], ["80,443", "2222,80,443"]),
        ("ch5-2", "q2", ["9.6p1", "OpenSSH_9.6p1 Ubuntu-3ubuntu13"], ["8.7", "19.6"]),
        ("ch5-2", "q3", ["CVE-2007-4723", "cve-2007-4723"], ["CVE-2009-0796"])]:
        x = c.exercise(ex).question(q)
        assert x.gradable and grade(x, x.answer) is True, (ex, q)
        for a in ok:
            assert grade(x, a) is True, (ex, q, a)
        for a in ng:
            assert grade(x, a) is False, (ex, q, a)


def test_ch6_checked():
    """実践 ch6-2（crt.sh）・ch6-8 q1 の判定。"""
    store.reload()
    c = store.courses["osint-advanced"]
    e = c.exercise("ch6-2")
    for q, ok, ng in [
        (e.question("q2"), ["CN=WR3", "Google Trust Services", "GTS CA 1D4"], ["Let's Encrypt"]),
        (e.question("q3"), ["2020-09-18T04:32:14", "Sep 18 04:32:14 2020 GMT", "2020/9/18 13:32:14 JST"], ["2020-09-18 05:32:14", "2020-11-17T05:44:22"]),
        (e.question("q4"), ["2020-09-18 05:32:14 UTC", "2020年9月18日 14:32"], ["2020-09-18 04:32:14"]),
        (c.exercise("ch6-8").question("q1"), ["TikTok", "tik tok"], ["Amazon"])]:
        assert q.gradable and grade(q, q.answer) is True, q.id
        for a in ok:
            assert grade(q, a) is True, (q.id, a)
        for a in ng:
            assert grade(q, a) is False, (q.id, a)


def test_notes(admin):
    """受講者のメモ：本人だけが読み書き、提出後・公開後も書ける、講師の画面・CSV には出ない、ダウンロードには入る。"""
    r = admin.post("/admin/events", data={"name": "メモ", "courses": ["osint-advanced"], "default_visible": "1"})
    eid = int(re.search(r"/admin/events/(\d+)", str(r.url)).group(1))
    admin.post(f"/admin/events/{eid}/participants", data={"lines": "nt01\nnt02"})
    p, q = TestClient(app), TestClient(app)
    p.post("/login", data={"user_id": "nt01"}); q.post("/login", data={"user_id": "nt02"})
    u = "/api/p/ex/osint-advanced/ch2-1"
    secret = "メモ-<b>103.77.242[.]187</b>-ひみつ"
    assert p.put(u + "/note", json={"body": secret}).status_code == 400  # CSRF ヘッダなし
    assert p.put(u + "/note", json={"body": secret}, headers=H).json()["ok"]
    assert p.get(u).json()["note"] == secret and q.get(u).json()["note"] == ""
    # 提出・解答公開のあとも書ける（回答は変えられない）
    p.put(u, json={"values": {"q1": "24"}, "submit": True}, headers=H)
    admin.post(f"/api/a/events/{eid}/ex/osint-advanced/ch2-1/state", json={"revealed": True}, headers=H)
    assert p.put(u, json={"values": {"q1": "1"}}, headers=H).status_code == 409
    assert p.put(u + "/note", json={"body": secret + "2"}, headers=H).status_code == 200
    assert p.get(u).json()["note"] == secret + "2"
    assert p.put(u + "/note", json={"body": "x" * 20001}, headers=H).status_code == 400
    assert p.put(u + "/note", json={"body": 1}, headers=H).status_code == 400
    # 講師の画面・CSV には出ない

    for url in [f"/admin/events/{eid}", f"/api/a/events/{eid}/ex/osint-advanced/ch2-1", f"/admin/events/{eid}/export.csv",
                f"/api/a/events/{eid}/board?course=osint-advanced"]:
        assert "ひみつ" not in admin.get(url).text, url
    # ダウンロードには入る（HTML として解釈しない）
    html = p.get("/p/download").text
    assert "ひみつ" in html and "&lt;b&gt;103.77.242[.]187&lt;/b&gt;" in html and "ひみつ" not in q.get("/p/download").text
    # 空にすると消える。回答の消去でメモも消える
    p.put(u + "/note", json={"body": "  "}, headers=H)
    assert p.get(u).json()["note"] == ""
    p.put(u + "/note", json={"body": "残る？"}, headers=H)
    admin.post(f"/admin/events/{eid}/reset", data={"confirm": "メモ"})
    assert p.get(u).json()["note"] == ""
    p.put(u + "/note", json={"body": "開催回の削除で消える"}, headers=H)
    from app.main import db
    assert db.one("SELECT COUNT(*) n FROM notes WHERE body=?", ("開催回の削除で消える",))["n"] == 1
    admin.post(f"/admin/events/{eid}/delete", data={"confirm": "メモ"})
    assert db.one("SELECT COUNT(*) n FROM notes WHERE body=?", ("開催回の削除で消える",))["n"] == 0


def test_download_html_layout():
    """ダウンロード用 HTML：表の設問は表、解説は箇条書き、入力した改行は残す。文字は HTML として解釈しない。"""
    from app.export import _answer_html, _key_html, _text_html
    store.reload()
    ex = store.courses["osint-advanced"].exercise("ho5")
    q5, q6 = ex.question("q5"), ex.question("q6")
    a = _answer_html(q5, {"cryptor.exe": {"VirusTotal の検知数": "57/70", "MalwareBazaar": "<b>なし</b>"}})
    assert "<th>cryptor.exe</th><td>57/70</td><td>—</td><td>&lt;b&gt;なし&lt;/b&gt;</td>" in a and "main.exe" not in a
    assert _key_html(q5, q5.key()["answer_text"]).count("<tr>") == 3
    assert "未回答" in _answer_html(q5, None) and "未回答" in _answer_html(q5, {})
    assert "以前の回答" in _answer_html(q5, "以前の回答")  # 形を変える前の文字列の回答
    assert _answer_html(q6, "1行目\n2行目 <i>") == "<div class='txt'>1行目\n2行目 &lt;i&gt;</div>"
    assert _text_html("前\n・a\n・<b>\n\n後") == "<p>前</p><ul><li>a</li><li>&lt;b&gt;</li></ul><p>後</p>"
    for c in store.courses.values():  # すべての設問の答え・解説で壊れない
        for e in c.exercises:
            for q in e.questions:
                t = _key_html(q, q.key()["answer_text"] or "") + _text_html(q.explanation or "")
                assert t.count("<ul>") == t.count("</ul>") and t.count("<table>") == t.count("</table>")
