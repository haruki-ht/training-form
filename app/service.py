"""開催回・演習の状態、回答の保存、採点結果と進捗の集計。"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from typing import Any

from .content import ContentStore, Course, Exercise, Question, field_marks, grade, is_answered, normalize, soft_miss, value_text
from .db import DB, now

STATUS_LABEL = {
    "none": "未着手", "draft": "入力中", "submitted": "提出済",
    "correct": "正解", "partial": "一部正解", "wrong": "不正解", "pending": "採点待ち",
    "checked": "確認済み",  # 受講者向け：正解はないが、不正解と言い切れるものもない（soft_miss だけ）
}


class Service:
    def __init__(self, db: DB, store: ContentStore):
        self.db = db
        self.store = store

    # ---------------------------------------------------------------- 開催回
    def event(self, eid: int) -> dict | None:
        r = self.db.one("SELECT * FROM events WHERE id=?", (eid,))
        if not r:
            return None
        e = dict(r)
        e["courses"] = json.loads(e["courses"])
        return e

    def events(self) -> list[dict]:
        out = []
        for r in self.db.q("SELECT e.*, (SELECT COUNT(*) FROM participants p WHERE p.event_id=e.id) AS n, "
                           "(SELECT COUNT(*) FROM submissions s JOIN participants p ON p.id=s.participant_id "
                           " WHERE p.event_id=e.id AND s.submitted_at IS NOT NULL) AS n_sub "
                           "FROM events e ORDER BY e.id DESC"):
            e = dict(r)
            e["courses"] = json.loads(e["courses"])
            out.append(e)
        return out

    def event_courses(self, ev: dict) -> list[Course]:
        return [c for c in self.store.courses.values() if c.id in ev["courses"]]

    # ---------------------------------------------------------------- 演習の状態
    def states(self, ev: dict) -> dict[tuple[str, str], dict]:
        out = {}
        for r in self.db.q("SELECT * FROM exercise_states WHERE event_id=?", (ev["id"],)):
            out[(r["course"], r["exercise_id"])] = self._state_dict(ev, r)
        return out

    def state(self, ev: dict, course: str, ex_id: str) -> dict:
        r = self.db.one("SELECT * FROM exercise_states WHERE event_id=? AND course=? AND exercise_id=?",
                        (ev["id"], course, ex_id))
        return self._state_dict(ev, r)

    @staticmethod
    def _state_dict(ev: dict, r) -> dict:
        if r is None:
            return {"visible": bool(ev["default_visible"]), "accepting": True, "revealed": False, "hints": [],
                    "started_at": None}
        return {"visible": bool(ev["default_visible"]) if r["visible"] is None else bool(r["visible"]),
                "accepting": bool(r["accepting"]), "revealed": bool(r["revealed"]),
                "hints": json.loads(r["hints"] or "[]"), "started_at": r["started_at"]}

    def set_state(self, ev: dict, course: str, ex_id: str, **changes: Any) -> dict:
        cur = self.state(ev, course, ex_id)
        cur.update({k: v for k, v in changes.items() if k in cur})
        self.db.x(
            "INSERT INTO exercise_states(event_id, course, exercise_id, visible, accepting, revealed, hints, started_at)"
            " VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(event_id, course, exercise_id) DO UPDATE SET"
            " visible=excluded.visible, accepting=excluded.accepting, revealed=excluded.revealed,"
            " hints=excluded.hints, started_at=excluded.started_at",
            (ev["id"], course, ex_id, int(cur["visible"]), int(cur["accepting"]), int(cur["revealed"]),
             json.dumps(sorted(set(cur["hints"]))), cur["started_at"]))
        return cur

    # ---------------------------------------------------------------- 回答
    def answers_of(self, pid: int, course: str | None = None) -> dict[tuple[str, str], dict[str, dict]]:
        sql = "SELECT * FROM answers WHERE participant_id=?"
        args: list = [pid]
        if course:
            sql += " AND course=?"
            args.append(course)
        out: dict[tuple[str, str], dict[str, dict]] = {}
        for r in self.db.q(sql, args):
            out.setdefault((r["course"], r["exercise_id"]), {})[r["question_id"]] = {
                "value": json.loads(r["value"]), "manual": r["manual_correct"], "updated_at": r["updated_at"]}
        return out

    def submissions_of(self, pid: int) -> dict[tuple[str, str], dict]:
        return {(r["course"], r["exercise_id"]): dict(r)
                for r in self.db.q("SELECT * FROM submissions WHERE participant_id=?", (pid,))}

    def notes_of(self, pid: int) -> dict[tuple[str, str], str]:
        """受講者本人のメモ（演習ごと）。講師向けの画面・集計では使わない。"""
        return {(r["course"], r["exercise_id"]): r["body"]
                for r in self.db.q("SELECT course, exercise_id, body FROM notes WHERE participant_id=?", (pid,))}

    def save_note(self, pid: int, course: str, ex_id: str, body: str) -> None:
        if body.strip():
            self.db.x("INSERT INTO notes(participant_id, course, exercise_id, body, updated_at) VALUES (?,?,?,?,?)"
                      " ON CONFLICT(participant_id, course, exercise_id) DO UPDATE SET body=excluded.body,"
                      " updated_at=excluded.updated_at", (pid, course, ex_id, body, now()))
        else:
            self.db.x("DELETE FROM notes WHERE participant_id=? AND course=? AND exercise_id=?", (pid, course, ex_id))

    def save(self, pid: int, course: Course, ex: Exercise, values: dict[str, Any], submit: bool) -> None:
        from .content import sanitize_value
        ts = now()
        stmts = []
        for q in ex.questions:
            if q.id not in values:
                continue
            v = sanitize_value(q, values[q.id])
            # 値が変わったら手動判定は取り消す
            stmts.append((
                "INSERT INTO answers(participant_id, course, exercise_id, question_id, value, updated_at)"
                " VALUES (?,?,?,?,?,?) ON CONFLICT(participant_id, course, exercise_id, question_id) DO UPDATE SET"
                " manual_correct=CASE WHEN answers.value=excluded.value THEN answers.manual_correct ELSE NULL END,"
                " value=excluded.value, updated_at=excluded.updated_at",
                (pid, course.id, ex.id, q.id, json.dumps(v, ensure_ascii=False), ts)))
        if submit:
            stmts.append((
                "INSERT INTO submissions(participant_id, course, exercise_id, status, submit_count, content_version,"
                " submitted_at, updated_at) VALUES (?,?,?,'submitted',1,?,?,?)"
                " ON CONFLICT(participant_id, course, exercise_id) DO UPDATE SET status='submitted',"
                " submit_count=submissions.submit_count+1, content_version=excluded.content_version,"
                " submitted_at=excluded.submitted_at, updated_at=excluded.updated_at",
                (pid, course.id, ex.id, course.version, ts, ts)))
        else:
            stmts.append((
                "INSERT INTO submissions(participant_id, course, exercise_id, status, content_version, updated_at)"
                " VALUES (?,?,?,'draft',?,?) ON CONFLICT(participant_id, course, exercise_id) DO UPDATE SET"
                " updated_at=excluded.updated_at",
                (pid, course.id, ex.id, course.version, ts)))
        self.db.tx(stmts)

    def reopen(self, pid: int, course: str, ex_id: str) -> None:
        """提出済みを「入力中」に戻す（受講者が修正するとき・講師が差し戻すとき）。"""
        self.db.x("UPDATE submissions SET status='draft', updated_at=? WHERE participant_id=? AND course=?"
                  " AND exercise_id=?", (now(), pid, course, ex_id))

    def set_manual(self, pid: int, course: str, ex_id: str, qid: str, value: int | None) -> None:
        cur = self.db.x("UPDATE answers SET manual_correct=? WHERE participant_id=? AND course=? AND exercise_id=?"
                        " AND question_id=?", (value, pid, course, ex_id, qid))
        if cur.rowcount == 0 and value is not None:
            # 未回答の設問にも × を付けられるように空の回答を作る
            self.db.x("INSERT INTO answers(participant_id, course, exercise_id, question_id, value, manual_correct,"
                      " updated_at) VALUES (?,?,?,?,?,?,?)", (pid, course, ex_id, qid, "null", value, now()))

    # ---------------------------------------------------------------- 要採点の指定
    def review_flags(self, course: Course) -> dict[tuple[str, str], bool]:
        """管理画面で変えた要採点の指定（YAML の既定と違うものだけ）。"""
        return {(r["exercise_id"], r["question_id"]): bool(r["review"])
                for r in self.db.q("SELECT * FROM review_flags WHERE course=?", (course.id,))}

    def review_set(self, course: Course) -> dict[str, set[str]]:
        """演習ID → 要採点の設問IDの集合（YAML の review に管理画面の指定を重ねたもの）。"""
        flags = self.review_flags(course)
        return {e.id: {q.id for q in e.questions if q.reviewable and flags.get((e.id, q.id), q.review)}
                for e in course.exercises}

    def set_review(self, course: Course, ex: Exercise, qids: list[str], value: bool | None) -> int:
        """要採点の指定を変える。value=None で YAML の既定に戻す。変えた設問の数を返す。"""
        ts = now()
        stmts = []
        for q in ex.questions:
            if q.id not in qids or not q.reviewable:
                continue
            if value is None or bool(value) == q.review:
                stmts.append(("DELETE FROM review_flags WHERE course=? AND exercise_id=? AND question_id=?",
                              (course.id, ex.id, q.id)))
            else:
                stmts.append(("INSERT INTO review_flags(course, exercise_id, question_id, review, updated_at)"
                              " VALUES (?,?,?,?,?) ON CONFLICT(course, exercise_id, question_id) DO UPDATE SET"
                              " review=excluded.review, updated_at=excluded.updated_at",
                              (course.id, ex.id, q.id, int(bool(value)), ts)))
        if stmts:
            self.db.tx(stmts)
        return len(stmts)

    # ---------------------------------------------------------------- 採点・状態
    @staticmethod
    def correctness(q: Question, ans: dict | None) -> bool | None:
        """講師の手動判定 > 自動採点。採点対象の設問が未回答なら不正解（×）。"""
        if ans and ans.get("manual") is not None:
            return bool(ans["manual"])
        if not q.gradable:
            return None
        v = (ans or {}).get("value")
        return grade(q, v) if is_answered(v) else False

    def ex_result(self, ex: Exercise, answers: dict[str, dict], sub: dict | None,
                  review: set[str] | None = None, revealed: bool = False) -> dict:
        """1人×1演習の状態と得点。review（要採点の設問ID）を渡すと、提出済みで講師が ○／× を
        まだ付けていない回答の数（pending）を数え、1 件以上なら状態を「採点待ち」にする。
        revealed（受講者向けの表示だけで渡す）：解答公開後はもう提出できないので、未提出でも「入力中」のままにせず、
        回答があれば採点結果、なければ未着手とする。記録（submissions）は変えない。"""
        marks = {q.id: self.correctness(q, answers.get(q.id)) for q in ex.questions}
        answered = sum(is_answered((answers.get(q.id) or {}).get("value")) for q in ex.questions)
        graded = [m for m in marks.values() if m is not None]
        score, total = sum(1 for m in graded if m), len(graded)
        submitted = bool(sub and sub["status"] == "submitted")
        pending = unchecked = 0
        if submitted and review is not None:
            for q in ex.questions:
                a = answers.get(q.id) or {}
                if not q.reviewable or not is_answered(a.get("value")) or a.get("manual") is not None:
                    continue
                if q.id in review:
                    pending += 1  # 要採点で ○／× 未付与 → 採点待ち
                else:
                    unchecked += 1  # 要採点ではないが、講師がまだ ○／× を付けていない記述（印だけ出す）
        if answered == 0 and (not sub or (revealed and not submitted)):
            status = "none"
        elif not submitted and not revealed:
            status = "draft"
        elif pending:
            status = "pending"
        elif total == 0:
            status = "submitted"
        elif score == total:
            status = "correct"
        elif score == 0:
            status = "wrong"
        else:
            status = "partial"
        soft = {q.id: s for q in ex.questions if (s := soft_miss(q, answers.get(q.id), marks[q.id]))}
        hard = any(m is False and qid not in soft for qid, m in marks.items())
        p_status = "checked" if status == "wrong" and not hard else status
        # 受講者向けの表示名：採点対象がない演習が未提出のまま公開されたとき、「提出済」とは書かない
        p_label = "解答公開" if status == "submitted" and not submitted else STATUS_LABEL[p_status]
        return {"status": status, "label": STATUS_LABEL[status], "score": score, "total": total, "p_label": p_label,
                "soft": soft, "p_status": p_status,
                "answered": answered, "questions": len(ex.questions), "marks": marks,
                "resubmitted": bool(sub and sub["submit_count"] > 1), "pending": pending, "unchecked": unchecked,
                "submitted_at": sub["submitted_at"] if sub else None}

    def participants(self, eid: int) -> list[dict]:
        return [dict(r) for r in self.db.q("SELECT * FROM participants WHERE event_id=? ORDER BY user_id", (eid,))]

    def board(self, ev: dict, course: Course, kind: str | None) -> dict:
        """進捗ボード：受講者 × 演習。"""
        exs = [e for e in course.exercises if not kind or e.kind == kind]
        parts = self.participants(ev["id"])
        ids = [p["id"] for p in parts]
        answers: dict[tuple[int, str], dict[str, dict]] = {}
        subs: dict[tuple[int, str], dict] = {}
        if ids:
            ph = ",".join("?" * len(ids))
            for r in self.db.q(f"SELECT * FROM answers WHERE course=? AND participant_id IN ({ph})", [course.id, *ids]):
                answers.setdefault((r["participant_id"], r["exercise_id"]), {})[r["question_id"]] = {
                    "value": json.loads(r["value"]), "manual": r["manual_correct"]}
            for r in self.db.q(f"SELECT * FROM submissions WHERE course=? AND participant_id IN ({ph})",
                               [course.id, *ids]):
                subs[(r["participant_id"], r["exercise_id"])] = dict(r)
        states = self.states(ev)
        review = self.review_set(course)
        rows = []
        col_stats = {e.id: Counter() for e in exs}
        for p in parts:
            cells = {}
            for e in exs:
                res = self.ex_result(e, answers.get((p["id"], e.id), {}), subs.get((p["id"], e.id)), review[e.id])
                cells[e.id] = {k: res[k] for k in ("status", "label", "score", "total", "answered", "questions",
                                                   "resubmitted", "pending", "unchecked", "submitted_at")}
                col_stats[e.id][res["status"]] += 1
                col_stats[e.id]["pending_answers"] += res["pending"]
            done = sum(1 for c in cells.values() if c["status"] not in ("none", "draft"))
            rows.append({"id": p["id"], "user_id": p["user_id"], "label": p["label"], "last_seen_at": p["last_seen_at"],
                         "cells": cells, "done": done})
        n = len(parts)
        cols = []
        for e in exs:
            st = states.get((course.id, e.id)) or self._state_dict(ev, None)
            c = col_stats[e.id]
            submitted = n - c["none"] - c["draft"]
            cols.append({"id": e.id, "title": e.title, "kind": e.kind, "kind_label": course.kind_label(e.kind),
                         "minutes": e.minutes, "mode": e.mode, "state": st, "submitted": submitted,
                         "draft": c["draft"], "correct": c["correct"], "partial": c["partial"], "wrong": c["wrong"],
                         "pending": c["pending"], "pending_answers": c["pending_answers"],
                         "review_questions": len(review[e.id]),
                         "rate": round(100 * submitted / n) if n else 0})
        return {"course_title": course.title, "participants": n, "kinds": course.kinds, "columns": cols, "rows": rows,
                "pending": sum(c["pending"] for c in cols)}

    # 進捗ボードの下の3つの欄（採点キュー・手が止まっている受講者・最近の動き）の判定のしきい値（分）
    IDLE_MIN = 10   # 入力中のまま、最後の保存からこの分数が過ぎたら「手が止まっている」
    AWAY_MIN = 5    # 受講者画面は 10 秒ごとに通信する。この分数アクセスがなければ画面を閉じている

    def activity(self, ev: dict, limit: int = 8) -> dict:
        """開催回の全講座について、採点キュー（古い提出から）・手が止まっている受講者・最近の提出を返す。"""
        parts = self.participants(ev["id"])
        by_id = {p["id"]: p for p in parts}
        courses = {c.id: c for c in self.event_courses(ev)}
        answers: dict[tuple[int, str, str], dict[str, dict]] = {}
        subs: list[dict] = []
        if parts:
            ph = ",".join("?" * len(parts))
            ids = list(by_id)
            for r in self.db.q(f"SELECT * FROM answers WHERE participant_id IN ({ph})", ids):
                answers.setdefault((r["participant_id"], r["course"], r["exercise_id"]), {})[r["question_id"]] = {
                    "value": json.loads(r["value"]), "manual": r["manual_correct"]}
            subs = [dict(r) for r in self.db.q(f"SELECT * FROM submissions WHERE participant_id IN ({ph})", ids)]
        states = self.states(ev)
        review = {cid: self.review_set(c) for cid, c in courses.items()}
        ts = now()
        t_now = datetime.fromisoformat(ts)

        def minutes_since(x: str | None) -> int | None:
            return None if not x else max(0, int((t_now - datetime.fromisoformat(x)).total_seconds() // 60))

        def ex_of(cid: str, eid: str) -> Exercise | None:
            c = courses.get(cid)
            return next((e for e in c.exercises if e.id == eid), None) if c else None

        def item(sub: dict, ex: Exercise) -> dict:
            p = by_id[sub["participant_id"]]
            return {"participant_id": p["id"], "user_id": p["user_id"], "label": p["label"], "course": sub["course"],
                    "course_title": courses[sub["course"]].title, "exercise_id": ex.id, "title": ex.title}

        # 1. 採点キュー：提出済み・要採点・回答あり・○／× なし。提出が古い順
        queue = []
        for sub in subs:
            ex = ex_of(sub["course"], sub["exercise_id"])
            if not ex or sub["status"] != "submitted":
                continue
            ans = answers.get((sub["participant_id"], sub["course"], ex.id), {})
            rv = review[sub["course"]][ex.id]
            for i, q in enumerate(ex.questions):
                a = ans.get(q.id) or {}
                if q.id in rv and q.reviewable and is_answered(a.get("value")) and a.get("manual") is None:
                    queue.append({**item(sub, ex), "question_id": q.id, "qno": i + 1, "prompt": q.prompt,
                                  "submitted_at": sub["submitted_at"], "minutes": minutes_since(sub["submitted_at"])})
        queue.sort(key=lambda x: (x["submitted_at"] or "", x["user_id"], x["qno"]))

        # 2. 手が止まっている受講者：1人1行。画面を閉じている（または未ログイン）＞ 入力中のまま止まっている
        stuck = []
        if ev["status"] == "open":
            drafts: dict[int, list[dict]] = {}
            for sub in subs:
                ex = ex_of(sub["course"], sub["exercise_id"])
                st = states.get((sub["course"], sub["exercise_id"])) or self._state_dict(ev, None)
                if ex and sub["status"] == "draft" and st["accepting"] and st["visible"]:
                    drafts.setdefault(sub["participant_id"], []).append({**item(sub, ex), "updated_at": sub["updated_at"],
                                                                         "minutes": minutes_since(sub["updated_at"])})
            for p in parts:
                seen = minutes_since(p["last_seen_at"])
                ds = sorted(drafts.get(p["id"], []), key=lambda d: d["updated_at"])
                base = {"participant_id": p["id"], "user_id": p["user_id"], "label": p["label"]}
                if p["last_seen_at"] is None:
                    stuck.append({**base, "reason": "never", "minutes": None})
                elif seen is not None and seen >= self.AWAY_MIN:
                    stuck.append({**base, "reason": "away", "minutes": seen, "draft": ds[0] if ds else None})
                elif ds and ds[0]["minutes"] is not None and ds[0]["minutes"] >= self.IDLE_MIN:
                    stuck.append({**base, "reason": "idle", "minutes": ds[0]["minutes"], "draft": ds[0]})
            order = {"idle": 0, "away": 1, "never": 2}  # 研修中に声をかけたい順
            stuck.sort(key=lambda x: (order[x["reason"]], -(x["minutes"] or 0), x["user_id"]))

        # 3. 最近の動き：提出・再提出、提出を取り消して修正中（受講者の「修正する」・講師の差し戻し）
        feed = []
        for sub in subs:
            ex = ex_of(sub["course"], sub["exercise_id"])
            if not ex or not sub["submitted_at"]:
                continue
            if sub["status"] == "submitted":
                kind = "resubmit" if sub["submit_count"] > 1 else "submit"
                at = sub["submitted_at"]
            else:
                kind, at = "reopen", sub["updated_at"]
            feed.append({**item(sub, ex), "kind": kind, "count": sub["submit_count"], "at": at, "minutes": minutes_since(at)})
        feed.sort(key=lambda x: x["at"], reverse=True)
        return {"now": ts, "idle_min": self.IDLE_MIN, "away_min": self.AWAY_MIN,
                "queue": queue[:limit], "queue_total": len(queue),
                "stuck": stuck[:limit], "stuck_total": len(stuck),
                "feed": feed[:limit]}

    def ex_stats(self, ev: dict, course: Course, ex: Exercise) -> dict:
        """問題ごとの回答率・正答率・選択肢ごとの件数・よくある誤答・記述の一覧。"""
        parts = {p["id"]: p for p in self.participants(ev["id"])}
        n = len(parts)
        by_q: dict[str, list[tuple[int, dict]]] = {q.id: [] for q in ex.questions}
        for r in self.db.q("SELECT a.* FROM answers a JOIN participants p ON p.id=a.participant_id"
                           " WHERE p.event_id=? AND a.course=? AND a.exercise_id=?", (ev["id"], course.id, ex.id)):
            if r["question_id"] in by_q:
                by_q[r["question_id"]].append((r["participant_id"], {"value": json.loads(r["value"]),
                                                                    "manual": r["manual_correct"]}))
        subs = {r["participant_id"]: dict(r) for r in self.db.q(
            "SELECT s.* FROM submissions s JOIN participants p ON p.id=s.participant_id WHERE p.event_id=?"
            " AND s.course=? AND s.exercise_id=?", (ev["id"], course.id, ex.id))}
        submitted = sum(1 for s in subs.values() if s["status"] == "submitted")
        review = self.review_set(course)[ex.id]
        flags = self.review_flags(course)
        qs = []
        for q in ex.questions:
            items = by_q[q.id]
            answered = [(pid, a) for pid, a in items if is_answered(a["value"])]
            marks = [self.correctness(q, a) for _, a in items]
            graded = [m for m in marks if m is not None]
            d: dict[str, Any] = {
                "id": q.id, "type": q.type, "prompt": q.prompt, "answered": len(answered),
                "graded": len(graded), "correct": sum(1 for m in graded if m),
                "answer_text": q.key()["answer_text"], "explanation": q.explanation, "gradable": q.gradable,
                "reviewable": q.reviewable, "review": q.id in review, "review_default": q.review,
                "review_changed": (ex.id, q.id) in flags,
            }
            if q.type in ("single", "multi"):
                cnt: Counter = Counter()
                for _, a in answered:
                    vals = a["value"] if isinstance(a["value"], list) else [a["value"]]
                    cnt.update(map(str, vals))
                ans = set(map(str, q.answer if isinstance(q.answer, list) else [q.answer])) if q.gradable else set()
                d["dist"] = [{"key": o["key"], "label": o["label"], "count": cnt.get(o["key"], 0),
                              "is_answer": o["key"] in ans} for o in q.options]
            elif q.type == "grid":
                d["grid"] = []
                for r in q.rows:
                    cnt = Counter(str(a["value"].get(r)) for _, a in answered
                                  if isinstance(a["value"], dict) and a["value"].get(r))
                    right = str(q.answer.get(r)) if q.gradable else None
                    d["grid"].append({"row": r, "cells": [{"key": c["key"], "count": cnt.get(c["key"], 0),
                                                           "is_answer": c["key"] == right} for c in q.columns]})
                d["columns"] = q.columns
            elif q.type == "short":
                cnt = Counter()
                disp = {}
                for _, a in answered:
                    k = normalize(a["value"])
                    cnt[k] += 1
                    disp.setdefault(k, str(a["value"]).strip())
                if q.gradable:
                    d["wrong_top"] = [{"text": disp[k], "count": c} for k, c in cnt.most_common()
                                      if not grade(q, disp[k])][:8]
                d["top"] = [{"text": disp[k], "count": c} for k, c in cnt.most_common(8)]
            elif q.type == "fields":
                # 欄ごとの正答率とよくある誤答（手動判定した回答も、欄ごとの自動採点の結果で数える）
                d["fields"] = []
                vals = [a["value"] for _, a in answered if isinstance(a["value"], dict)]
                ms = [field_marks(q, {"value": v}) or {} for v in vals]
                for f in q.fields:
                    cnt, disp = Counter(), {}
                    for v in vals:
                        if t := str(v.get(f.id) or "").strip():
                            k = normalize(t)
                            cnt[k] += 1
                            disp.setdefault(k, t)
                    d["fields"].append({
                        "label": f.prompt, "gradable": f.gradable, "graded": len(vals) if f.gradable else 0,
                        "correct": sum(1 for x in ms if x.get(f.id)),
                        "top": [{"text": disp[k], "count": c} for k, c in cnt.most_common()
                                if not f.gradable or not grade(f, disp[k])][:8]})
            if q.type in ("short", "long", "grid_text", "fields"):
                d["texts"] = [{"participant_id": pid, "user_id": parts[pid]["user_id"] if pid in parts else "?",
                               "text": value_text(q, a["value"]), "manual": a["manual"],
                               "submitted": (subs.get(pid) or {}).get("status") == "submitted"}
                              for pid, a in sorted(answered, key=lambda x: parts.get(x[0], {}).get("user_id", ""))]
                if q.reviewable:
                    n_open = sum(1 for t in d["texts"] if t["submitted"] and t["manual"] is None)
                    d["pending" if d["review"] else "unchecked"] = n_open
            qs.append(d)
        return {"participants": n, "submitted": submitted,
                "pending": sum(q.get("pending", 0) for q in qs), "review_count": len(review),
                "reviewable_count": sum(1 for q in ex.questions if q.reviewable), "drafts": sum(1 for s in subs.values()
                                                                         if s["status"] == "draft"),
                "state": self.state(ev, course.id, ex.id), "questions": qs}
