"""受講者に配る解答・解説の一覧を PDF にする（WeasyPrint：HTML＋CSS → PDF）。

講師メモ・正規表現・「講座前に確認」の印など講師向けの情報は入れない。
WeasyPrint は Pango と日本語フォント（Dockerfile で fonts-ipaexfont-gothic）を使う。
"""
from __future__ import annotations

from typing import Any

from .content import Course, Exercise, Question, answer_text

PLACEHOLDER = "講座前に確認"  # 値が決まっていない設問の answer に入れている文言


def grid_text_cells(q: Question, text: str) -> list[tuple[str, list[str]]] | None:
    """表（記述）の解答例が「行：値／値／値」の形なら、行ごとの値の並びにする（画面の fbTable と同じ判定）。"""
    out = []
    for line in [x for x in text.splitlines() if x.strip()]:
        r = next((x for x in q.rows if line.startswith(x + "：") or line.startswith(x + ":")), None)
        if r is None:
            return None
        cells = [c.strip() for c in line[len(r) + 1:].split("／")]
        if len(cells) != len(q.columns):
            return None
        out.append((r, cells))
    return out or None


def grid_text_rows(q: Question, text: str) -> list[tuple[str, str]] | None:
    """表（記述）の解答例を、行ごとに「列：値」を並べた文にする（PDF 用）。"""
    rows = grid_text_cells(q, text)
    return rows and [(r, "\n".join(f"{c['label']}：{v}" for c, v in zip(q.columns, cells))) for r, cells in rows]


def question_view(q: Question, with_accept: bool) -> dict[str, Any]:
    """設問 1 つの表示内容。grid は行ごとの表にする。"""
    v: dict[str, Any] = {"prompt": q.prompt, "type": q.type, "options": [], "rows": [], "answer": "", "accept": [],
                         "explanation": q.explanation or "", "pending": False}
    a = q.answer
    if q.type in ("single", "multi"):
        right = {str(x) for x in (a if isinstance(a, list) else [a])} if a is not None else set()
        v["options"] = [(o["key"], o["label"], o["key"] in right) for o in q.options]
    if q.type == "grid" and isinstance(a, dict):
        lab = {c["key"]: c["label"] for c in q.columns}
        v["rows"] = [(r, f"{a[r]}" + (f"：{lab[a[r]]}" if a.get(r) in lab and lab[a[r]] != a[r] else "")) for r in q.rows if r in a]
    elif q.type == "grid_text" and isinstance(a, str) and (rows := grid_text_rows(q, a)):
        v["rows"] = rows
    elif q.type == "grid_text" and isinstance(a, dict):
        v["rows"] = [(r, " ／ ".join(f"{c['label']}：{(a.get(r) or {}).get(c['key'], '')}" for c in q.columns)) for r in q.rows if r in a]
    elif q.type == "fields":
        for f in q.fields:
            t = "講師の説明を参照" if PLACEHOLDER in str(f.answer or "") else str(f.answer or "—")
            if with_accept and f.accept and PLACEHOLDER not in str(f.answer or ""):
                t += "（別解：" + "　／　".join(f.accept) + "）"
            v["rows"].append((f.prompt, t))
    elif q.type == "short":
        v["answer"] = "" if a is None else str(a)
        v["accept"] = list(q.accept) if with_accept else []
    else:
        # answer_text の「（別解：…）」は short だけなので、ここでは選択・記述の正解の文
        v["answer"] = answer_text(q)
    v["pending"] = PLACEHOLDER in str(a or "")
    if v["pending"]:
        v["answer"], v["rows"], v["accept"] = "", [], []
    return v


def pending_questions(exs: list[Exercise]) -> list[tuple[Exercise, int, Question]]:
    """答えが決まっていない（講座前に確認のまま）設問。PDF では「—」になる。"""
    return [(e, i, q) for e in exs for i, q in enumerate(e.questions, 1) 
            if any(PLACEHOLDER in str(x.answer or "") for x in [q, *q.fields])]


def build_html(env, course: Course, exs: list[Exercise], *, title: str, subtitle: str, generated: str,
               context: bool, explanation: bool, accept: bool) -> str:
    groups = []
    for k in course.kinds:
        xs = [e for e in exs if e.kind == k["id"]]
        if xs:
            groups.append({"label": k["label"], "exercises": [
                {"title": e.title, "context": e.context if context else "",
                 "questions": [question_view(q, accept) for q in e.questions]} for e in xs]})
    return env.get_template("pdf_answers.html").render(
        title=title, subtitle=subtitle, generated=generated, groups=groups, explanation=explanation,
        n_ex=len(exs), n_q=sum(len(e.questions) for e in exs))


def render_pdf(html: str) -> bytes:
    from weasyprint import HTML  # 重いので使うときだけ読み込む
    return HTML(string=html).write_pdf()
