"""トレーニング解答フォーム（FastAPI）。

受講者：ユーザIDだけでログイン → 講座・演習の種類を切り替えて回答（自動保存）→ 演習単位で提出 → 解答をHTMLで保存
管理者：開催回の作成・受講者IDの登録、進捗ボード、演習の公開／締切／解答公開／ヒント公開、集計、CSV、設問の再読み込み
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
import unicodedata
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from . import content_edit, export
from .content import MODES, ContentError, ContentStore
from .db import DB, JST, fmt_time, now
from .service import STATUS_LABEL, Service

log = logging.getLogger("uvicorn.error")

BASE = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE.parent / "data"))
CONTENT_DIR = Path(os.environ.get("CONTENT_DIR", BASE.parent / "content"))
APP_TITLE = os.environ.get("APP_TITLE", "トレーニング解答フォーム")
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"
VERSION = os.environ.get("APP_VERSION", "dev")


def _secret_key() -> str:
    k = os.environ.get("SECRET_KEY")
    if k:
        return k
    f = DATA_DIR / "secret_key"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        f.write_text(secrets.token_urlsafe(48))
        f.chmod(0o600)
    return f.read_text().strip()


# ------------------------------------------------------------------ パスワード
def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return f"scrypt${salt.hex()}${h.hex()}"


def check_password(pw: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
        calc = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1)
        return hmac.compare_digest(calc.hex(), h)
    except Exception:
        return False


def norm_uid(s: str) -> str:
    return unicodedata.normalize("NFKC", s or "").strip().lower()


UID_RE = re.compile(r"^[a-z0-9][a-z0-9_.@-]{0,63}$")

# ------------------------------------------------------------------ アプリ
db = DB(DATA_DIR / "app.db")
store = ContentStore(CONTENT_DIR)
store.reload()
svc = Service(db, store)

if not db.one("SELECT 1 FROM admins LIMIT 1"):
    u, pw = os.environ.get("ADMIN_USER", "admin"), os.environ.get("ADMIN_PASSWORD")
    if pw:
        db.x("INSERT INTO admins(username, password_hash, created_at) VALUES (?,?,?)", (u, hash_password(pw), now()))
        db.audit("system", "admin.bootstrap", u)

app = FastAPI(title=APP_TITLE, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=_secret_key(), session_cookie="tf_session", max_age=14 * 86400,
                   same_site="lax", https_only=COOKIE_SECURE)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
if (CONTENT_DIR / "assets").is_dir():
    app.mount("/content-assets", StaticFiles(directory=CONTENT_DIR / "assets"), name="assets")
tpl = Jinja2Templates(directory=BASE / "templates")
tpl.env.globals.update(APP_TITLE=APP_TITLE, VERSION=VERSION, fmt_time=fmt_time, MODES=MODES,
                       STATUS_LABEL=STATUS_LABEL)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    t0 = time.monotonic()
    resp = await call_next(request)
    dt = time.monotonic() - t0
    if dt > 2:  # 遅いリクエストを記録して原因を追えるようにする
        log.warning("slow request %.1fs %s %s", dt, request.method, request.url.path)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("Cache-Control", "no-store")
    return resp


def render(request: Request, name: str, **ctx) -> HTMLResponse:
    ctx.setdefault("admin", request.session.get("admin"))
    ctx.setdefault("flash", request.session.pop("flash", None))
    return tpl.TemplateResponse(request, name, ctx)


def flash(request: Request, msg: str) -> None:
    request.session["flash"] = msg


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def require_json_header(request: Request) -> None:
    # 他サイトからの送信（CSRF）を防ぐ：独自ヘッダは単純なフォーム送信では付けられない
    if request.headers.get("x-requested-with") != "fetch":
        raise HTTPException(400, "bad request")


# ================================================================== 受講者
def current_participant(request: Request) -> tuple[dict, dict] | None:
    pid = request.session.get("pid")
    if not pid:
        return None
    p = db.one("SELECT * FROM participants WHERE id=?", (pid,))
    if not p:
        request.session.pop("pid", None)
        return None
    ev = svc.event(p["event_id"])
    if not ev or ev["status"] != "open":
        return None
    return dict(p), ev


def need_participant(request: Request) -> tuple[dict, dict]:
    cur = current_participant(request)
    if not cur:
        raise HTTPException(401, "ログインしてください")
    return cur


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    if current_participant(request):
        return redirect("/p")
    return render(request, "login.html", events=None, user_id="")


@app.post("/login")
def login(request: Request, user_id: str = Form(""), event_id: int | None = Form(None)):
    uid = norm_uid(user_id)
    if not UID_RE.match(uid):
        return render(request, "login.html", error="ユーザIDを確認してください（半角英数字と _ . - @）。",
                      events=None, user_id=user_id)
    open_events = [e for e in svc.events() if e["status"] == "open"]
    if event_id is not None:
        open_events = [e for e in open_events if e["id"] == event_id]
    registered = [(e, db.one("SELECT * FROM participants WHERE event_id=? AND user_id=?", (e["id"], uid)))
                  for e in open_events]
    hits = [(e, p) for e, p in registered if p]
    if not hits:
        self_reg = [e for e in open_events if e["allow_self_register"]]
        if len(self_reg) == 1:
            ev = self_reg[0]
            db.x("INSERT OR IGNORE INTO participants(event_id, user_id, created_at) VALUES (?,?,?)",
                 (ev["id"], uid, now()))
            db.audit(uid, "participant.self_register", ev["name"])
            hits = [(ev, db.one("SELECT * FROM participants WHERE event_id=? AND user_id=?", (ev["id"], uid)))]
        elif len(self_reg) > 1:
            return render(request, "login.html", events=self_reg, user_id=uid,
                          error="参加する研修を選んでください。")
        else:
            return render(request, "login.html", events=None, user_id=user_id,
                          error="このユーザIDは、受付中の研修に登録されていません。講師に確認してください。")
    if len(hits) > 1:
        return render(request, "login.html", events=[e for e, _ in hits], user_id=uid,
                      error="このユーザIDは複数の研修に登録されています。参加する研修を選んでください。")
    ev, p = hits[0]
    request.session["pid"] = p["id"]
    db.x("UPDATE participants SET last_seen_at=? WHERE id=?", (now(), p["id"]))
    return redirect("/p")


@app.post("/logout")
def logout(request: Request):
    request.session.pop("pid", None)
    return redirect("/")


@app.get("/p", response_class=HTMLResponse)
def participant_page(request: Request):
    cur = current_participant(request)
    if not cur:
        return redirect("/")
    p, ev = cur
    return render(request, "participant.html", p=p, ev=ev)


def _visible_courses(ev: dict) -> list:
    return svc.event_courses(ev)


@app.get("/api/p/state")
def p_state(request: Request):
    p, ev = need_participant(request)
    db.x("UPDATE participants SET last_seen_at=? WHERE id=?", (now(), p["id"]))
    states = svc.states(ev)
    ans = svc.answers_of(p["id"])
    subs = svc.submissions_of(p["id"])
    courses = []
    for c in _visible_courses(ev):
        exs = []
        for e in c.exercises:
            st = states.get((c.id, e.id)) or svc._state_dict(ev, None)
            if not st["visible"]:
                continue
            res = svc.ex_result(e, ans.get((c.id, e.id), {}), subs.get((c.id, e.id)), revealed=st["revealed"])
            show = st["revealed"] or (ev["instant_feedback"] and res["status"] not in ("none", "draft"))
            status = res["p_status"] if show or res["status"] in ("none", "draft") else "submitted"
            exs.append({"id": e.id, "kind": e.kind, "title": e.title, "chapter": e.chapter, "minutes": e.minutes,
                        "mode": e.mode, "accepting": st["accepting"], "revealed": st["revealed"],
                        "hints": len(st["hints"]), "status": status, "label": res["p_label"] if show else STATUS_LABEL[status],
                        "score": res["score"] if show else None, "total": res["total"] if show else None})
        courses.append({"id": c.id, "title": c.title, "description": c.description,
                        "kinds": [k for k in c.kinds if any(x["kind"] == k["id"] for x in exs)], "exercises": exs})
    return {"event": {"name": ev["name"], "notice": ev["notice"]}, "user_id": p["user_id"], "courses": courses}


def _p_exercise(request: Request, course: str, ex_id: str):
    p, ev = need_participant(request)
    c = store.get(course)
    if not c or course not in ev["courses"]:
        raise HTTPException(404, "講座がありません")
    e = c.exercise(ex_id)
    if not e:
        raise HTTPException(404, "演習がありません")
    st = svc.state(ev, course, ex_id)
    if not st["visible"]:
        raise HTTPException(403, "この演習はまだ公開されていません")
    return p, ev, c, e, st


@app.get("/api/p/ex/{course}/{ex_id}")
def p_exercise(request: Request, course: str, ex_id: str):
    p, ev, c, e, st = _p_exercise(request, course, ex_id)
    ans = svc.answers_of(p["id"], course).get((course, ex_id), {})
    sub = svc.submissions_of(p["id"]).get((course, ex_id))
    res = svc.ex_result(e, ans, sub, revealed=st["revealed"])
    from .content import field_marks, is_answered
    show = st["revealed"] or bool(ev["instant_feedback"] and sub and sub["status"] == "submitted")
    data: dict[str, Any] = {
        "course": c.id, "id": e.id, "kind": e.kind, "kind_label": c.kind_label(e.kind), "title": e.title,
        "chapter": e.chapter, "minutes": e.minutes, "mode": e.mode, "mode_label": MODES.get(e.mode, e.mode),
        "context": e.context, "images": e.images,
        "hints": [h for i, h in enumerate(e.hints) if i in st["hints"]],
        "questions": [q.public() for q in e.questions],
        "values": {qid: a["value"] for qid, a in ans.items()},
        "status": res["p_status"] if show or res["status"] in ("none", "draft") else "submitted", "submitted": bool(sub and sub["status"] == "submitted"),
        "submitted_at": fmt_time(sub["submitted_at"]) if sub else "",
        "editable": st["accepting"] and not st["revealed"], "accepting": st["accepting"],
        "revealed": st["revealed"], "feedback": None,
        "note": svc.notes_of(p["id"]).get((course, ex_id), ""),
    }
    if show:
        rv = svc.review_set(c)[e.id]  # 要採点で、講師がまだ ○／× を付けていない回答は「採点待ち」と表示する
        data["feedback"] = {q.id: {"correct": res["marks"][q.id], "soft": res["soft"].get(q.id, ""), "pending": bool(
                                q.id in rv and res["marks"][q.id] is None and is_answered((ans.get(q.id) or {}).get("value"))), "fields": field_marks(q, ans.get(q.id)), **q.key()}
                            for q in e.questions}
        data["score"], data["total"] = res["score"], res["total"]
    for h in data["hints"]:
        h.pop("volatile", None)
    return data


@app.put("/api/p/ex/{course}/{ex_id}")
async def p_save(request: Request, course: str, ex_id: str):
    require_json_header(request)
    p, ev, c, e, st = _p_exercise(request, course, ex_id)
    body = await request.json()
    values = body.get("values") or {}
    submit = bool(body.get("submit"))
    if not st["accepting"] or st["revealed"]:
        raise HTTPException(409, "この演習の受付は終了しています")
    if not isinstance(values, dict) or len(json.dumps(values)) > 200_000:
        raise HTTPException(400, "回答が大きすぎます")
    sub = svc.submissions_of(p["id"]).get((course, ex_id))
    if sub and sub["status"] == "submitted" and not submit:
        raise HTTPException(409, "提出済みです。修正するときは「修正する」を押してください")
    svc.save(p["id"], c, e, values, submit)
    if submit:
        db.audit(p["user_id"], "submit", f"{ev['name']} {course}/{ex_id}")
    return {"ok": True, "saved_at": fmt_time(now())}


NOTE_MAX = 20000


@app.put("/api/p/ex/{course}/{ex_id}/note")
async def p_note(request: Request, course: str, ex_id: str):
    """受講者のメモ。採点しないので、提出後・締切後・解答公開後も書ける。"""
    require_json_header(request)
    p, ev, c, e, st = _p_exercise(request, course, ex_id)
    body = await request.json()
    text = body.get("body") if isinstance(body, dict) else None
    if not isinstance(text, str):
        raise HTTPException(400, "メモの形式が正しくありません")
    if len(text) > NOTE_MAX:
        raise HTTPException(400, f"メモが長すぎます（{NOTE_MAX:,} 文字まで）")
    svc.save_note(p["id"], course, ex_id, text)
    return {"ok": True, "saved_at": fmt_time(now())}


@app.post("/api/p/ex/{course}/{ex_id}/reopen")
def p_reopen(request: Request, course: str, ex_id: str):
    require_json_header(request)
    p, ev, c, e, st = _p_exercise(request, course, ex_id)
    if not st["accepting"] or st["revealed"]:
        raise HTTPException(409, "この演習の受付は終了しています")
    svc.reopen(p["id"], course, ex_id)
    return {"ok": True}


# ================================================================== 受講者向けの使い方・操作体験（ログイン不要）
@app.get("/help", response_class=HTMLResponse)
def help_page(request: Request):
    return render(request, "help.html")


def _demo_course():
    """操作体験の設問（app/demo/demo.yaml）。content/ とは別なので、開催回の講座には出ない。"""
    global _DEMO
    if _DEMO is None:
        import yaml as _y
        from .content import parse_course
        _DEMO = parse_course(_y.safe_load((BASE / "demo" / "demo.yaml").read_text(encoding="utf-8")), "demo.yaml")
    return _DEMO


_DEMO = None


@app.get("/demo", response_class=HTMLResponse)
def demo_page(request: Request):
    return render(request, "participant.html", demo=True, p={"user_id": "demo"}, ev={"name": "操作の体験"})


@app.get("/api/demo/course")
def demo_course():
    """体験ページの演習（受講者の画面と同じ形）。入力・提出の状態は受講者のブラウザが持つ。"""
    c = _demo_course()
    return {"id": c.id, "title": c.title, "kinds": c.kinds, "exercises": [
        {"id": e.id, "kind": e.kind, "kind_label": c.kind_label(e.kind), "title": e.title, "chapter": e.chapter,
         "minutes": e.minutes, "mode": e.mode, "mode_label": MODES.get(e.mode, e.mode), "context": e.context,
         "images": e.images, "hints": [{k: v for k, v in h.items() if k != "volatile"} for h in e.hints],
         "questions": [q.public() for q in e.questions]} for e in c.exercises]}


@app.post("/api/demo/grade")
async def demo_grade(request: Request):
    """体験ページの提出：本番と同じ判定で採点して返す（何も記録しない）。"""
    require_json_header(request)
    from .content import field_marks, sanitize_value
    body = await request.json()
    e = _demo_course().exercise(str(body.get("exercise_id") or ""))
    values = body.get("values") or {}
    if not e or not isinstance(values, dict) or len(json.dumps(values)) > 50_000:
        raise HTTPException(400, "bad request")
    ans = {q.id: {"value": sanitize_value(q, values[q.id]), "manual": None} for q in e.questions if q.id in values}
    res = svc.ex_result(e, ans, {"status": "submitted", "submit_count": 1, "submitted_at": now()})
    return {"status": res["p_status"], "label": STATUS_LABEL[res["p_status"]], "score": res["score"], "total": res["total"],
            "feedback": {q.id: {"correct": res["marks"][q.id], "soft": res["soft"].get(q.id, ""), "fields": field_marks(q, ans.get(q.id)), **q.key()}
                         for q in e.questions},
            "submitted_at": fmt_time(now())}


@app.get("/p/download")
def p_download(request: Request):
    p, ev = need_participant(request)
    html = export.participant_html(svc, ev, p, datetime.now(JST).strftime("%Y-%m-%d %H:%M"))
    fn = f"answers_{p['user_id']}_{datetime.now(JST).strftime('%Y%m%d')}.html"
    return Response(html, media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fn)}"})


# ================================================================== 管理者
def need_admin(request: Request) -> str:
    a = request.session.get("admin")
    if not a or not db.one("SELECT 1 FROM admins WHERE username=?", (a,)):
        raise HTTPException(401)
    return a


@app.exception_handler(401)
async def unauth(request: Request, exc: HTTPException):
    if request.url.path.startswith("/admin"):
        return redirect("/admin/login")
    return JSONResponse({"detail": exc.detail or "ログインしてください"}, status_code=401)


def get_event(eid: int) -> dict:
    ev = svc.event(eid)
    if not ev:
        raise HTTPException(404, "開催回がありません")
    return ev


@app.get("/admin/login", response_class=HTMLResponse)
def admin_login_page(request: Request):
    return render(request, "admin_login.html", no_bootstrap=not db.one("SELECT 1 FROM admins LIMIT 1"))


_fail: dict[str, list[float]] = {}


@app.post("/admin/login")
def admin_login(request: Request, username: str = Form(""), password: str = Form("")):
    import time
    ip = request.client.host if request.client else "-"
    recent = [t for t in _fail.get(ip, []) if time.time() - t < 300]
    if len(recent) >= 10:
        return render(request, "admin_login.html", error="ログインの失敗が続いたため、5分ほど待ってください。")
    r = db.one("SELECT * FROM admins WHERE username=?", (username.strip(),))
    if not r or not check_password(password, r["password_hash"]):
        _fail[ip] = recent + [time.time()]
        db.audit(username or "-", "admin.login_failed", ip)
        return render(request, "admin_login.html", error="ユーザ名またはパスワードが違います。")
    _fail.pop(ip, None)
    request.session["admin"] = r["username"]
    db.audit(r["username"], "admin.login", ip)
    return redirect("/admin")


@app.post("/admin/logout")
def admin_logout(request: Request):
    request.session.pop("admin", None)
    return redirect("/admin/login")


@app.get("/admin", response_class=HTMLResponse)
def admin_home(request: Request):
    need_admin(request)
    today = date.today().isoformat()
    return render(request, "admin_home.html", events=svc.events(), courses=list(store.courses.values()),
                  titles={c.id: c.title for c in store.courses.values()},
                  errors=store.errors, today=today)


def _parse_courses(form_courses: list[str]) -> list[str]:
    cs = [c for c in store.courses if c in form_courses]  # 並びは設問データの order 順
    if not cs:
        raise HTTPException(400, "講座を1つ以上選んでください")
    return cs


@app.post("/admin/events")
async def admin_create_event(request: Request):
    a = need_admin(request)
    form = await request.form()
    name = str(form.get("name", "")).strip()
    if not name:
        flash(request, "開催回の名前を入れてください")
        return redirect("/admin")
    courses = _parse_courses(form.getlist("courses"))
    cur = db.x("INSERT INTO events(name, courses, status, allow_self_register, instant_feedback, default_visible,"
               " retention_until, created_at) VALUES (?,?,?,?,?,?,?,?)",
               (name, json.dumps(courses), "open", int(bool(form.get("allow_self_register"))),
                int(bool(form.get("instant_feedback"))), int(bool(form.get("default_visible"))),
                form.get("retention_until") or None, now()))
    db.audit(a, "event.create", name)
    return redirect(f"/admin/events/{cur.lastrowid}")


@app.get("/admin/events/{eid}", response_class=HTMLResponse)
def admin_event(request: Request, eid: int, course: str | None = None, kind: str | None = None):
    need_admin(request)
    ev = get_event(eid)
    cs = svc.event_courses(ev)
    return render(request, "admin_event.html", ev=ev, courses=cs, all_courses=list(store.courses.values()),
                  participants=svc.participants(eid), sel_course=course or (cs[0].id if cs else ""), sel_kind=kind or "")


@app.post("/admin/events/{eid}/settings")
async def admin_event_settings(request: Request, eid: int):
    a = need_admin(request)
    ev = get_event(eid)
    form = await request.form()
    courses = _parse_courses(form.getlist("courses"))
    db.x("UPDATE events SET name=?, courses=?, status=?, allow_self_register=?, instant_feedback=?,"
         " default_visible=?, retention_until=? WHERE id=?",
         (str(form.get("name") or ev["name"]).strip(), json.dumps(courses),
          "open" if form.get("status") == "open" else "closed", int(bool(form.get("allow_self_register"))),
          int(bool(form.get("instant_feedback"))), int(bool(form.get("default_visible"))),
          form.get("retention_until") or None, eid))
    db.audit(a, "event.settings", ev["name"])
    flash(request, "設定を保存しました")
    return redirect(f"/admin/events/{eid}#settings")


@app.post("/admin/events/{eid}/notice")
def admin_notice(request: Request, eid: int, notice: str = Form("")):
    a = need_admin(request)
    get_event(eid)
    db.x("UPDATE events SET notice=? WHERE id=?", (notice.strip()[:2000], eid))
    db.audit(a, "event.notice", notice[:200])
    flash(request, "お知らせを更新しました（受講者の画面に数秒で表示されます）")
    return redirect(f"/admin/events/{eid}#settings")


@app.post("/admin/events/{eid}/participants")
def admin_add_participants(request: Request, eid: int, lines: str = Form(""), prefix: str = Form(""),
                           count: int = Form(0), start: int = Form(1), digits: int = Form(2)):
    a = need_admin(request)
    get_event(eid)
    entries: list[tuple[str, str]] = []
    for line in lines.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        uid, _, label = re.split(r"[,\t]", line, maxsplit=1)[0], None, ""
        cols = re.split(r"[,\t]", line, maxsplit=1)
        uid, label = cols[0], (cols[1].strip() if len(cols) > 1 else "")
        entries.append((norm_uid(uid), label[:100]))
    if prefix and count > 0:
        pfx = norm_uid(prefix)
        entries += [(f"{pfx}{n:0{max(1, min(digits, 6))}d}", "") for n in range(start, start + min(count, 500))]
    bad = [u for u, _ in entries if not UID_RE.match(u)]
    if bad:
        flash(request, f"使えないユーザIDがあります（半角英数字と _ . - @）：{', '.join(bad[:5])}")
        return redirect(f"/admin/events/{eid}#participants")
    added = 0
    for uid, label in entries:
        cur = db.x("INSERT OR IGNORE INTO participants(event_id, user_id, label, created_at) VALUES (?,?,?,?)",
                   (eid, uid, label, now()))
        added += cur.rowcount
    db.audit(a, "participants.add", f"event={eid} added={added}")
    flash(request, f"{added} 件のユーザIDを登録しました（重複 {len(entries) - added} 件は無視）")
    return redirect(f"/admin/events/{eid}#participants")


@app.post("/admin/events/{eid}/participants/{pid}/delete")
def admin_del_participant(request: Request, eid: int, pid: int):
    a = need_admin(request)
    p = db.one("SELECT * FROM participants WHERE id=? AND event_id=?", (pid, eid))
    if p:
        db.x("DELETE FROM participants WHERE id=?", (pid,))
        db.audit(a, "participant.delete", f"event={eid} {p['user_id']}")
        flash(request, f"{p['user_id']} と回答を削除しました")
    return redirect(f"/admin/events/{eid}#participants")


@app.get("/admin/events/{eid}/participants/{pid}", response_class=HTMLResponse)
def admin_participant(request: Request, eid: int, pid: int):
    need_admin(request)
    ev = get_event(eid)
    p = db.one("SELECT * FROM participants WHERE id=? AND event_id=?", (pid, eid))
    if not p:
        raise HTTPException(404)
    ans = svc.answers_of(pid)
    subs = svc.submissions_of(pid)
    blocks = []
    from .content import value_text
    for c in svc.event_courses(ev):
        review = svc.review_set(c)
        for e in c.exercises:
            a_ex = ans.get((c.id, e.id), {})
            sub = subs.get((c.id, e.id))
            res = svc.ex_result(e, a_ex, sub, review[e.id])
            blocks.append({"course": c, "ex": e, "res": res, "sub": sub,
                           "rows": [{"q": q, "text": value_text(q, (a_ex.get(q.id) or {}).get("value")),
                                     "fmarks": _field_lines(q, a_ex.get(q.id)),
                                     "manual": (a_ex.get(q.id) or {}).get("manual"), "mark": res["marks"][q.id],
                                     "review": q.id in review[e.id]}
                                    for q in e.questions]})
    return render(request, "admin_participant.html", ev=ev, p=dict(p), blocks=blocks)


def _field_lines(q, ans: dict | None) -> list[tuple[str, bool | None]]:
    """fields の回答を欄ごとに（「見出し：回答」, 正誤）で返す。欄ごとの判定がなければ空。"""
    from .content import field_marks
    fm, v = field_marks(q, ans), (ans or {}).get("value")
    if fm is None or not isinstance(v, dict):
        return []
    return [(f"{f.prompt}：{v.get(f.id) or '（未入力）'}", fm[f.id]) for f in q.fields]


@app.post("/admin/events/{eid}/participants/{pid}/reopen")
def admin_reopen(request: Request, eid: int, pid: int, course: str = Form(...), ex_id: str = Form(...)):
    a = need_admin(request)
    get_event(eid)
    svc.reopen(pid, course, ex_id)
    db.audit(a, "submission.reopen", f"pid={pid} {course}/{ex_id}")
    flash(request, "提出を差し戻しました（受講者は再提出できます）")
    return redirect(f"/admin/events/{eid}/participants/{pid}")


@app.get("/admin/events/{eid}/ex/{course}/{ex_id}", response_class=HTMLResponse)
def admin_exercise(request: Request, eid: int, course: str, ex_id: str):
    need_admin(request)
    ev = get_event(eid)
    c = store.get(course)
    e = c.exercise(ex_id) if c else None
    if not e:
        raise HTTPException(404)
    idx = c.exercises.index(e)
    nav = {"prev": c.exercises[idx - 1] if idx > 0 else None,
           "next": c.exercises[idx + 1] if idx + 1 < len(c.exercises) else None}
    return render(request, "admin_exercise.html", ev=ev, c=c, e=e, nav=nav, screen=False)


@app.get("/admin/events/{eid}/screen/{course}/{ex_id}", response_class=HTMLResponse)
def admin_screen(request: Request, eid: int, course: str, ex_id: str):
    """投影用：回答の分布だけを大きく表示する。"""
    need_admin(request)
    ev = get_event(eid)
    c = store.get(course)
    e = c.exercise(ex_id) if c else None
    if not e:
        raise HTTPException(404)
    return render(request, "admin_screen.html", ev=ev, c=c, e=e)


@app.get("/api/a/events/{eid}/board")
def a_board(request: Request, eid: int, course: str, kind: str | None = None):
    need_admin(request)
    ev = get_event(eid)
    c = store.get(course)
    if not c:
        raise HTTPException(404)
    return svc.board(ev, c, kind or None)


@app.get("/api/a/events/{eid}/activity")
def a_activity(request: Request, eid: int):
    """進捗ボードの下の欄：採点キュー・手が止まっている受講者・最近の動き。"""
    need_admin(request)
    return svc.activity(get_event(eid))


@app.get("/api/a/events/{eid}/ex/{course}/{ex_id}")
def a_ex_stats(request: Request, eid: int, course: str, ex_id: str):
    need_admin(request)
    ev = get_event(eid)
    c = store.get(course)
    e = c.exercise(ex_id) if c else None
    if not e:
        raise HTTPException(404)
    return svc.ex_stats(ev, c, e)


@app.post("/api/a/events/{eid}/ex/{course}/{ex_id}/state")
async def a_set_state(request: Request, eid: int, course: str, ex_id: str):
    require_json_header(request)
    a = need_admin(request)
    ev = get_event(eid)
    c = store.get(course)
    e = c.exercise(ex_id) if c else None
    if not e:
        raise HTTPException(404)
    body = await request.json()
    ch: dict[str, Any] = {}
    for k in ("visible", "accepting", "revealed"):
        if k in body:
            ch[k] = bool(body[k])
    if "hints" in body:
        ch["hints"] = [int(i) for i in body["hints"] if 0 <= int(i) < len(e.hints)]
    if body.get("timer") == "start":
        ch["started_at"] = now()
        ch.setdefault("visible", True)
    elif body.get("timer") == "reset":
        ch["started_at"] = None
    st = svc.set_state(ev, course, ex_id, **ch)
    db.audit(a, "exercise.state", f"{ev['name']} {course}/{ex_id} {json.dumps(ch, ensure_ascii=False)}")
    return st


@app.post("/api/a/events/{eid}/bulk")
async def a_bulk(request: Request, eid: int):
    """種類（タブ）単位でまとめて公開・締切・解答公開。"""
    require_json_header(request)
    a = need_admin(request)
    ev = get_event(eid)
    body = await request.json()
    c = store.get(body.get("course", ""))
    field = body.get("field")
    if not c or field not in ("visible", "accepting", "revealed"):
        raise HTTPException(400)
    exs = [e for e in c.exercises if not body.get("kind") or e.kind == body["kind"]]
    for e in exs:
        svc.set_state(ev, c.id, e.id, **{field: bool(body.get("value"))})
    db.audit(a, "exercise.bulk", f"{ev['name']} {c.id} kind={body.get('kind')} {field}={body.get('value')}")
    return {"ok": True, "count": len(exs)}


@app.post("/api/a/events/{eid}/manual")
async def a_manual(request: Request, eid: int):
    require_json_header(request)
    a = need_admin(request)
    get_event(eid)
    b = await request.json()
    p = db.one("SELECT * FROM participants WHERE id=? AND event_id=?", (int(b["participant_id"]), eid))
    if not p:
        raise HTTPException(404)
    v = b.get("value")
    svc.set_manual(p["id"], b["course"], b["exercise_id"], b["question_id"], None if v is None else int(bool(v)))
    db.audit(a, "answer.manual", f"{p['user_id']} {b['course']}/{b['exercise_id']}/{b['question_id']}={v}")
    return {"ok": True}


@app.post("/api/a/review")
async def a_review(request: Request):
    """要採点（講師が ○／× を付ける設問）の指定を変える。全開催回に共通。value=null で YAML の既定に戻す。"""
    require_json_header(request)
    a = need_admin(request)
    b = await request.json()
    c = store.get(str(b.get("course", "")))
    e = c.exercise(str(b.get("exercise_id", ""))) if c else None
    if not e:
        raise HTTPException(404)
    qids = b.get("question_ids")
    qids = [q.id for q in e.questions] if qids is None else [str(x) for x in qids]
    v = b.get("value")
    n = svc.set_review(c, e, qids, None if v is None else bool(v))
    db.audit(a, "review.set", f"{c.id}/{e.id} {','.join(qids)}={v}")
    return {"ok": True, "count": n}


@app.get("/admin/events/{eid}/export.csv")
def admin_export(request: Request, eid: int):
    a = need_admin(request)
    ev = get_event(eid)
    db.audit(a, "event.export_csv", ev["name"])
    fn = f"answers_{ev['id']}_{datetime.now(JST).strftime('%Y%m%d_%H%M')}.csv"
    return Response(export.answers_csv(svc, ev), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fn)}"})


@app.get("/admin/events/{eid}/participants/{pid}/download")
def admin_participant_download(request: Request, eid: int, pid: int):
    need_admin(request)
    ev = get_event(eid)
    p = db.one("SELECT * FROM participants WHERE id=? AND event_id=?", (pid, eid))
    if not p:
        raise HTTPException(404)
    html = export.participant_html(svc, ev, dict(p), datetime.now(JST).strftime("%Y-%m-%d %H:%M"))
    fn = f"answers_{p['user_id']}_{datetime.now(JST).strftime('%Y%m%d')}.html"
    return Response(html, media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fn)}"})


@app.post("/admin/events/{eid}/delete")
def admin_delete_event(request: Request, eid: int, confirm: str = Form(""), back: str = Form("")):
    a = need_admin(request)
    ev = get_event(eid)
    if confirm.strip() != ev["name"]:
        flash(request, "確認のための名前が一致しません。削除していません。")
        return redirect("/admin" if back == "list" else f"/admin/events/{eid}#danger")
    db.x("DELETE FROM events WHERE id=?", (eid,))
    db.audit(a, "event.delete", ev["name"])
    flash(request, f"開催回「{ev['name']}」と、その受講者・回答をすべて削除しました")
    return redirect("/admin")


@app.post("/admin/events/{eid}/reset")
def admin_reset_event(request: Request, eid: int, confirm: str = Form("")):
    """リハーサル後などに、受講者IDは残して回答と演習の状態だけを消す。"""
    a = need_admin(request)
    ev = get_event(eid)
    if confirm.strip() != ev["name"]:
        flash(request, "確認のための名前が一致しません。消去していません。")
        return redirect(f"/admin/events/{eid}#danger")
    db.tx([("DELETE FROM answers WHERE participant_id IN (SELECT id FROM participants WHERE event_id=?)", (eid,)),
           ("DELETE FROM submissions WHERE participant_id IN (SELECT id FROM participants WHERE event_id=?)", (eid,)),
           ("DELETE FROM notes WHERE participant_id IN (SELECT id FROM participants WHERE event_id=?)", (eid,)),
           ("DELETE FROM exercise_states WHERE event_id=?", (eid,))])
    db.audit(a, "event.reset", ev["name"])
    flash(request, "回答・メモと演習の状態を消去しました（ユーザIDは残っています）")
    return redirect(f"/admin/events/{eid}")


# ---------------------------------------------------------------- 設問データ
@app.get("/admin/content", response_class=HTMLResponse)
def admin_content(request: Request):
    need_admin(request)
    edits = {}
    labels = {"content.edit": "画面で編集", "content.create": "画面で作成", "content.upload": "アップロード"}
    for r in db.q("SELECT ts, actor, action, detail FROM audit_log WHERE action IN ('content.edit','content.create','content.upload')"
                  " ORDER BY id"):
        edits[r["detail"].split(" ")[0].split("（")[0]] = {"ts": r["ts"], "actor": r["actor"], "label": labels[r["action"]]}
    return render(request, "admin_content.html", courses=list(store.courses.values()), errors=store.errors,
                  content_dir=str(CONTENT_DIR), edits=edits)


@app.post("/admin/content/reload")
def admin_content_reload(request: Request):
    a = need_admin(request)
    store.reload()
    db.audit(a, "content.reload", json.dumps({"ok": list(store.courses), "ng": list(store.errors)}))
    flash(request, "設問データを読み直しました" + (f"（エラー {len(store.errors)} 件）" if store.errors else ""))
    return redirect("/admin/content")


# ---------------------------------------------------------------- 解答フォーム（講座）の新規作成・アップロード
TEMPLATE_FILE = "_template.yaml"  # content/ のひな形（_ で始まるので講座としては読み込まれない）


def _new_defaults() -> dict:
    orders = [c.order for c in store.courses.values()]
    return {"course": "", "title": "", "description": "", "source": TEMPLATE_FILE,
            "version": datetime.now(JST).strftime("%Y-%m"), "order": (max(orders) // 10 * 10 + 10) if orders else 10}


def _render_new(request: Request, error: str | None = None, form: dict | None = None, upload_error: str | None = None):
    return render(request, "admin_content_new.html", f={**_new_defaults(), **(form or {})}, courses=list(store.courses.values()),
                  has_template=(CONTENT_DIR / TEMPLATE_FILE).is_file(), writable=os.access(CONTENT_DIR, os.W_OK),
                  error=error, upload_error=upload_error)


@app.get("/admin/content/new", response_class=HTMLResponse)
def admin_content_new(request: Request):
    need_admin(request)
    return _render_new(request)


@app.get("/admin/content/new/template.yaml")
def admin_content_template(request: Request):
    """ひな形の YAML をダウンロードする（手元で書いてからアップロードするとき）。"""
    need_admin(request)
    path = CONTENT_DIR / TEMPLATE_FILE
    if not path.is_file():
        raise HTTPException(404)
    return Response(path.read_bytes(), media_type="application/x-yaml; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=template.yaml"})


@app.post("/admin/content/new")
def admin_content_create(request: Request, course: str = Form(""), title: str = Form(""), source: str = Form(TEMPLATE_FILE),
                         version: str = Form(""), order: str = Form("90"), description: str = Form("")):
    """ひな形（または既存の講座の複製）から、新しい講座の YAML を作る。"""
    a = need_admin(request)
    form = {"course": course.strip(), "title": title.strip(), "source": source, "version": version.strip(),
            "order": order.strip(), "description": description.strip()}
    cid = form["course"]
    from .content import ID_RE
    if not ID_RE.match(cid):
        return _render_new(request, "講座IDは英数字と - _ . で、英数字から始めてください（例：phishing-2027）", form)
    if not form["title"]:
        return _render_new(request, "名前を入れてください", form)
    if store.get(cid):
        return _render_new(request, f"講座ID「{cid}」はすでにあります（{store.get(cid).source}）。別のIDにしてください", form)
    try:
        order_n = int(form["order"] or 90)
    except ValueError:
        return _render_new(request, "並び順は数字で入れてください", form)
    srcs = {TEMPLATE_FILE: CONTENT_DIR / TEMPLATE_FILE, **{c.source: CONTENT_DIR / c.source for c in store.courses.values()}}
    src = srcs.get(source)
    if not src or not src.is_file():
        return _render_new(request, "ひな形が見つかりません", form)
    path = CONTENT_DIR / f"{cid}.yaml"
    if path.exists():
        return _render_new(request, f"content/{path.name} がすでにあります（読み込みエラーのファイルかもしれません）。別のIDにしてください", form)
    try:
        text = content_edit.from_template(src.read_text(encoding="utf-8"), cid, form["title"],
                                          form["version"] or _new_defaults()["version"], order_n, form["description"] or None)
        c = content_edit.check_course_text(text, path.name)
        content_edit.write_new(path, text)
    except ContentError as ex:
        return _render_new(request, str(ex), form)
    except OSError as ex:
        return _render_new(request, f"ファイルを作れません（{ex.strerror}）。サーバの content/ の権限を確認してください", form)
    store.reload()
    db.audit(a, "content.create", f"{path.name}（ひな形 {source}）")
    flash(request, f"解答フォーム「{c.title}」を作りました（content/{path.name}）。各演習の「編集」で設問・正解を直せます。"
                   "演習・設問を増やすときは YAML をダウンロードして編集し、「YAML ファイルから作る」で上書きしてください。")
    return redirect(f"/admin/content/{cid}")


@app.post("/admin/content/upload")
async def admin_content_upload(request: Request, file: UploadFile = File(...), overwrite: str = Form("")):
    """YAML ファイルから講座を作る。同じ講座IDがあるときは overwrite のときだけ置き換える（前の版はバックアップ）。"""
    a = need_admin(request)
    raw = await file.read(content_edit.MAX_UPLOAD + 1)
    name = Path(file.filename or "").name
    if not name.lower().endswith((".yaml", ".yml")):
        return _render_new(request, upload_error="拡張子が .yaml か .yml のファイルを選んでください")
    try:
        text = content_edit.decode_upload(raw)
        c = content_edit.check_course_text(text, name)
    except ContentError as ex:
        return _render_new(request, upload_error=str(ex))
    old = store.get(c.id)
    path = CONTENT_DIR / (old.source if old else f"{c.id}.yaml")
    if path.exists() and not overwrite:
        what = f"講座ID「{c.id}」（{old.title}）" if old else f"content/{path.name}"
        return _render_new(request, upload_error=f"{what}はすでにあります。置き換えるときは「同じ講座IDがあれば上書きする」にチェックしてください")
    try:
        if path.exists():
            stamp = datetime.now(JST).strftime("%Y%m%d_%H%M%S")
            bk = content_edit.write_atomic(path, text, DATA_DIR / "backup" / "content", stamp)
            note = f"上書き（バックアップ {bk.name}）"
        else:
            content_edit.write_new(path, text)
            note = "新規"
    except OSError as ex:
        return _render_new(request, upload_error=f"ファイルに書き込めません（{ex.strerror}）。サーバの content/ の権限を確認してください")
    store.reload()
    db.audit(a, "content.upload", f"{path.name} {note}（元のファイル名 {name}）")
    warn = f" 警告 {len(c.warnings)} 件は「設問データ」に表示しています。" if c.warnings else ""
    flash(request, f"「{c.title}」を{'置き換え' if note != '新規' else '作成し'}ました（content/{path.name}、{len(c.exercises)} 演習）。{warn}")
    return redirect(f"/admin/content/{c.id}")


@app.get("/admin/content/{course}", response_class=HTMLResponse)
def admin_content_course(request: Request, course: str, volatile: int = 0, kind: str = ""):
    need_admin(request)
    c = store.get(course)
    if not c:
        raise HTTPException(404)
    if kind not in {k["id"] for k in c.kinds}:
        kind = ""
    return render(request, "admin_key.html", c=c, only_volatile=bool(volatile), sel_kind=kind)


def _course_path(c) -> Path:
    path = (CONTENT_DIR / c.source).resolve()
    if path.parent != CONTENT_DIR.resolve() or not path.is_file():
        raise HTTPException(404)
    return path


@app.get("/admin/content/{course}/download")
def admin_content_download(request: Request, course: str):
    """設問データ（YAML）をそのままダウンロードする。画面で編集した内容を GitHub に反映するときに使う。"""
    a = need_admin(request)
    c = store.get(course)
    if not c:
        raise HTTPException(404)
    path = _course_path(c)
    db.audit(a, "content.download", c.source)
    return Response(path.read_bytes(), media_type="application/x-yaml; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(c.source)}"})


@app.get("/admin/content/{course}/edit/{ex_id}", response_class=HTMLResponse)
def admin_content_edit(request: Request, course: str, ex_id: str, back: str = ""):
    need_admin(request)
    c = store.get(course)
    e = c.exercise(ex_id) if c else None
    if not e:
        raise HTTPException(404)
    text = _course_path(c).read_text(encoding="utf-8")
    review = svc.review_set(c)[e.id]
    idx = c.exercises.index(e)
    nav = {"prev": c.exercises[idx - 1] if idx > 0 else None,
           "next": c.exercises[idx + 1] if idx + 1 < len(c.exercises) else None}
    if not back.startswith("/admin/"):
        back = f"/admin/content/{c.id}#ex-{e.id}"
    return render(request, "admin_edit.html", c=c, e=e, review=review, nav=nav, back=back, back_q=quote(back),
                  base_hash=content_edit.file_hash(text), writable=os.access(_course_path(c).parent, os.W_OK))


@app.post("/api/a/content/{course}/{ex_id}")
async def a_content_save(request: Request, course: str, ex_id: str):
    """演習の設問データを YAML に書き戻す。dry_run なら変更点（差分）だけ返す。"""
    require_json_header(request)
    a = need_admin(request)
    c = store.get(course)
    e = c.exercise(ex_id) if c else None
    if not e:
        raise HTTPException(404)
    body = await request.json()
    path = _course_path(c)
    old = path.read_text(encoding="utf-8")
    try:
        text, new = content_edit.edit_exercise(path, c, ex_id, body.get("data") or {}, body.get("base_hash"))
    except ContentError as ex:
        return JSONResponse({"ok": False, "error": str(ex)}, status_code=422)
    import difflib
    diff = "\n".join(difflib.unified_diff(old.splitlines(), text.splitlines(), c.source, c.source + "（保存後）",
                                          lineterm="", n=1))
    warns = [w for w in new.warnings if f"/{ex_id}" in w]
    if body.get("dry_run") or text == old:
        return {"ok": True, "changed": text != old, "diff": diff, "warnings": warns}
    stamp = datetime.now(JST).strftime("%Y%m%d_%H%M%S")
    try:
        bk = content_edit.write_atomic(path, text, DATA_DIR / "backup" / "content", stamp)
    except OSError as ex:
        return JSONResponse({"ok": False, "error": f"ファイルに書き込めません（{ex.strerror}）。サーバの content/ の権限を確認してください"},
                            status_code=500)
    # 要採点は、画面の指定も含めて YAML に書いたので、管理画面の指定は消す（YAML の値＝表示中の値）
    qs = body["data"].get("questions") or {}
    svc.set_review(c, e, [q for q in qs if "review" in qs[q]], None)
    store.reload()
    db.audit(a, "content.edit", f"{c.source} {ex_id}（バックアップ {bk.name}）")
    return {"ok": True, "changed": True, "diff": diff, "warnings": warns, "hash": content_edit.file_hash(text),
            "error": store.errors.get(c.source)}


@app.post("/api/a/grade-test")
async def a_grade_test(request: Request):
    """編集画面の「判定を試す」：短文の正解・別解・正規表現で、試しの回答が正解になるかを返す。"""
    require_json_header(request)
    need_admin(request)
    from .content import Question, _compile, _patterns, grade, normalize, normalize_light, split_items
    b = await request.json()
    warns: list[str] = []
    pats = _patterns([str(x) for x in (b.get("pattern") or []) if str(x).strip()], "正規表現", warns)
    q = Question(id="t", type="short", prompt="t", answer=(str(b.get("answer") or "").strip() or None),
                 accept=[str(x).strip() for x in (b.get("accept") or []) if str(x).strip()], pattern=pats,
                 items=bool(b.get("items")), gradable=True)
    v = str(b.get("value") or "")
    by, hit = "", None
    lines = [ln.strip() for ln in v.splitlines() if ln.strip()]
    if v.strip():
        n = normalize(",".join(lines))
        same = (lambda a: split_items(v) == split_items(a)) if q.items else (lambda a: n == normalize(a))
        if q.answer and same(q.answer):
            by = "正解と一致" + ("・順不同" if q.items else "")
        elif any(same(a) for a in q.accept):
            by = "別解と一致" + ("・順不同" if q.items else "")
        else:
            hit = next((p for p in pats for f in {n, normalize_light(", ".join(lines))} if _compile(p).fullmatch(f)), None)
            by = " と一致・正規表現" if hit else ""
    return {"correct": bool(v.strip()) and bool(grade(q, v)), "by": by, "pattern": hit if v.strip() and not by.startswith(("正解", "別解")) else None, "errors": warns,
            "normalized": ([" | ".join(sorted(split_items(v)))] if q.items and v.strip() else
                           [normalize(",".join(lines)), normalize_light(", ".join(lines))])}


# ---------------------------------------------------------------- 受講者に配る解答・解説の PDF
def _pdf_target(ev_id: int | None, course: str) -> tuple[dict | None, Any]:
    ev = get_event(ev_id) if ev_id else None
    courses = svc.event_courses(ev) if ev else list(store.courses.values())
    c = next((x for x in courses if x.id == course), None) or (courses[0] if ev and courses else None)
    if not c:
        raise HTTPException(404, "講座がありません")
    return ev, c


def _pdf_exercises(ev: dict | None, c, kinds: list[str], scope: str) -> list:
    exs = [e for e in c.exercises if not kinds or e.kind in kinds]
    if ev and scope in ("visible", "revealed"):
        states = svc.states(ev)
        st = lambda e: states.get((c.id, e.id)) or svc._state_dict(ev, None)  # noqa: E731
        exs = [e for e in exs if st(e)["revealed" if scope == "revealed" else "visible"]]
    return exs


@app.get("/admin/answers-pdf", response_class=HTMLResponse)
def admin_answers_pdf_page(request: Request, course: str = "", ev: int | None = None):
    """受講者に配る解答・解説の PDF の、範囲と内容を選ぶ画面。"""
    need_admin(request)
    event, c = _pdf_target(ev, course)
    from . import answer_pdf
    courses = svc.event_courses(event) if event else list(store.courses.values())
    counts, kind_counts = {}, {}
    if event:
        for sc in ("all", "visible", "revealed"):
            counts[sc] = len(_pdf_exercises(event, c, [], sc))
        for k in c.kinds:  # 種類ごとの演習数と、そのうち解答を公開した数
            kind_counts[k["id"]] = (len(_pdf_exercises(event, c, [k["id"]], "all")),
                                    len(_pdf_exercises(event, c, [k["id"]], "revealed")))
    pend = answer_pdf.pending_questions(c.exercises)
    return render(request, "admin_answers_pdf.html", ev=event, c=c, courses=courses, counts=counts, pending=pend,
                  kind_counts=kind_counts,
                  default_title=f"{c.title} 解答・解説", default_sub=event["name"] if event else "")


@app.get("/admin/answers.pdf")
def admin_answers_pdf(request: Request, course: str = "", ev: int | None = None,
                      scope: str = "all", context: int = 0, explanation: int = 0, accept: int = 0,
                      title: str = "", subtitle: str = "", html: int = 0):
    a = need_admin(request)
    event, c = _pdf_target(ev, course)
    kinds = [k for k in (request.query_params.getlist("kinds") or []) if k]
    exs = _pdf_exercises(event, c, kinds, scope)
    if not exs:
        flash(request, "選んだ範囲・種類に当てはまる演習がありません。"
                       + ("「解答を公開した演習だけ」は、解答を公開した演習だけが対象です。" if scope == "revealed" else "")
                       + "範囲か演習の種類を見直してください。")
        return redirect(f"/admin/answers-pdf?course={quote(c.id)}" + (f"&ev={event['id']}" if event else ""))
    from . import answer_pdf
    doc = answer_pdf.build_html(tpl.env, c, exs, title=title.strip()[:120] or f"{c.title} 解答・解説",
                                subtitle=subtitle.strip()[:120], generated=datetime.now(JST).strftime("%Y-%m-%d"),
                                context=bool(context), explanation=bool(explanation), accept=bool(accept))
    if html:  # 画面で確かめる（PDF と同じ内容の HTML）
        return HTMLResponse(doc)
    try:
        pdf = answer_pdf.render_pdf(doc)
    except ImportError:
        raise HTTPException(500, "PDF を作る部品（WeasyPrint）がありません。サーバのイメージを作り直してください")
    db.audit(a, "answers.pdf", f"{c.id} {len(exs)} 演習" + (f"（{event['name']}）" if event else ""))
    fn = f"{c.id}_answers_{datetime.now(JST).strftime('%Y%m%d')}.pdf"
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fn)}"})


@app.get("/admin/content/{course}/key.md")
def admin_key_md(request: Request, course: str, volatile: int = 0):
    need_admin(request)
    c = store.get(course)
    if not c:
        raise HTTPException(404)
    fn = f"{c.id}_{'volatile' if volatile else 'answer_key'}_{c.version}.md"
    return Response(export.answer_key_md(c, bool(volatile)), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fn)}"})


@app.get("/admin/content/{course}/preview/{ex_id}", response_class=HTMLResponse)
def admin_preview(request: Request, course: str, ex_id: str):
    """受講者画面の見え方を確認する（回答は保存しない）。"""
    need_admin(request)
    c = store.get(course)
    e = c.exercise(ex_id) if c else None
    if not e:
        raise HTTPException(404)
    data = {"course": c.id, "id": e.id, "kind_label": c.kind_label(e.kind), "title": e.title, "chapter": e.chapter,
            "minutes": e.minutes, "mode": e.mode, "mode_label": MODES.get(e.mode, e.mode), "context": e.context,
            "images": e.images, "hints": [{"title": h["title"], "body": h["body"]} for h in e.hints],
            "questions": [q.public() for q in e.questions], "values": {}, "status": "none", "submitted": False,
            "editable": True, "accepting": True, "revealed": True,
            "feedback": {q.id: {"correct": None, **q.key()} for q in e.questions}}
    return render(request, "admin_preview.html", c=c, e=e, data=data)


# ---------------------------------------------------------------- 管理者アカウント・記録
@app.get("/admin/accounts", response_class=HTMLResponse)
def admin_accounts(request: Request):
    need_admin(request)
    return render(request, "admin_accounts.html",
                  admins=[dict(r) for r in db.q("SELECT id, username, created_at FROM admins ORDER BY id")])


@app.post("/admin/accounts")
def admin_accounts_add(request: Request, username: str = Form(...), password: str = Form(...)):
    a = need_admin(request)
    username = username.strip()
    if not re.match(r"^[A-Za-z0-9_.@-]{1,64}$", username) or len(password) < 10:
        flash(request, "ユーザ名は半角英数字、パスワードは10文字以上にしてください")
        return redirect("/admin/accounts")
    db.x("INSERT OR IGNORE INTO admins(username, password_hash, created_at) VALUES (?,?,?)",
         (username, hash_password(password), now()))
    db.audit(a, "admin.add", username)
    flash(request, f"管理者 {username} を追加しました")
    return redirect("/admin/accounts")


@app.post("/admin/accounts/password")
def admin_password(request: Request, current: str = Form(...), new: str = Form(...)):
    a = need_admin(request)
    r = db.one("SELECT * FROM admins WHERE username=?", (a,))
    if not check_password(current, r["password_hash"]) or len(new) < 10:
        flash(request, "現在のパスワードが違うか、新しいパスワードが10文字未満です")
        return redirect("/admin/accounts")
    db.x("UPDATE admins SET password_hash=? WHERE id=?", (hash_password(new), r["id"]))
    db.audit(a, "admin.password", a)
    flash(request, "パスワードを変更しました")
    return redirect("/admin/accounts")


@app.post("/admin/accounts/{aid}/delete")
def admin_accounts_delete(request: Request, aid: int):
    a = need_admin(request)
    r = db.one("SELECT * FROM admins WHERE id=?", (aid,))
    if r and r["username"] != a:
        db.x("DELETE FROM admins WHERE id=?", (aid,))
        db.audit(a, "admin.delete", r["username"])
        flash(request, f"管理者 {r['username']} を削除しました")
    else:
        flash(request, "自分自身は削除できません")
    return redirect("/admin/accounts")


@app.get("/admin/audit", response_class=HTMLResponse)
def admin_audit(request: Request):
    need_admin(request)
    return render(request, "admin_audit.html",
                  rows=[dict(r) for r in db.q("SELECT * FROM audit_log ORDER BY id DESC LIMIT 500")])


@app.get("/favicon.ico")
def favicon():
    return Response(status_code=204)


@app.get("/healthz")
def healthz():
    db.one("SELECT 1")
    return PlainTextResponse("ok")
