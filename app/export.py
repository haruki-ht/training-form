"""出力：回答 CSV、受講者の解答 HTML（ダウンロード用）、講師用の答えの一覧（Markdown）。"""
from __future__ import annotations

import csv
import io
import json
import re
from html import escape as h

from .answer_pdf import grid_text_cells
from .content import Course, MODES, Question, value_text
from .db import DB, fmt_time
from .service import Service


def answers_csv(svc: Service, ev: dict) -> str:
    """1行 = 受講者 × 設問。Excel で開けるよう BOM 付きで返す。"""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["開催回", "ユーザID", "メモ", "講座", "講座の版", "演習ID", "演習", "種類", "設問ID", "設問", "形式",
                "回答", "自動採点", "手動判定", "正誤", "演習の状態", "提出日時", "提出回数", "回答更新日時"])
    reviews = {c.id: svc.review_set(c) for c in svc.event_courses(ev)}
    for p in svc.participants(ev["id"]):
        ans = svc.answers_of(p["id"])
        subs = svc.submissions_of(p["id"])
        for c in svc.event_courses(ev):
            for e in c.exercises:
                a_ex = ans.get((c.id, e.id), {})
                sub = subs.get((c.id, e.id))
                if not a_ex and not sub:
                    continue
                res = svc.ex_result(e, a_ex, sub, reviews[c.id][e.id])
                for q in e.questions:
                    a = a_ex.get(q.id)
                    from .content import grade
                    auto = grade(q, a["value"]) if a else None
                    mark = res["marks"][q.id]
                    w.writerow([ev["name"], p["user_id"], p["label"], c.title, c.version, e.id, e.title,
                                c.kind_label(e.kind), q.id, q.prompt, q.type,
                                value_text(q, a["value"]) if a else "",
                                "" if auto is None else ("○" if auto else "×"),
                                "" if not a or a["manual"] is None else ("○" if a["manual"] else "×"),
                                "" if mark is None else ("○" if mark else "×"),
                                res["label"], fmt_time(sub["submitted_at"]) if sub else "",
                                sub["submit_count"] if sub else 0, fmt_time(a["updated_at"]) if a else ""])
    return "﻿" + buf.getvalue()


def answer_key_md(c: Course, only_volatile: bool = False) -> str:
    """講師用の答えの一覧（Markdown）。解答例資料の下書きにも使う。"""
    out = [f"# {c.title} 解答一覧（版 {c.version}）", ""]
    if only_volatile:
        out += ["講座前に確認が必要な値（volatile）だけを載せています。", ""]
    for kind in c.kinds:
        exs = [e for e in c.exercises if e.kind == kind["id"] and (not only_volatile or e.volatile)]
        if not exs:
            continue
        out += [f"## {kind['label']}", ""]
        for e in exs:
            out += [f"### {e.title}", ""]
            meta = [f"章 {e.chapter}" if e.chapter else "", f"目安 {e.minutes} 分" if e.minutes else "",
                    MODES.get(e.mode, e.mode)]
            out += ["- " + "／".join(m for m in meta if m), ""]
            if e.context:
                out += ["```", e.context, "```", ""]
            if e.note:
                out += [f"> 講師メモ：{e.note}", ""]
            for h in e.hints:
                if only_volatile and not h["volatile"]:
                    continue
                out += [f"**{h['title']}**{' 【講座前に確認】' if h['volatile'] else ''}", "", "```", h["body"],
                        "```", ""]
            for i, q in enumerate(e.questions, 1):
                if only_volatile and not q.volatile:
                    continue
                flag = " 【講座前に確認】" if q.volatile else ""
                auto = "（自動採点）" if q.gradable else ""
                out.append(f"{i}. **{q.prompt}**{flag}{auto}")
                if q.options:
                    out.append("    - 選択肢：" + " ／ ".join(f"{o['key']}：{o['label']}" if o["key"] != o["label"]
                                                          else o["key"] for o in q.options))
                k = q.key()
                if k["answer_text"]:
                    out.append("    - 答え：" + k["answer_text"].replace("\n", " ／ "))
                if q.pattern:
                    out.append("    - 正規表現：" + "　".join(f"`{x}`" for x in q.pattern))
                for f in q.fields:
                    if f.pattern:
                        out.append(f"    - 正規表現（{f.prompt}）：" + "　".join(f"`{x}`" for x in f.pattern))
                if q.explanation:
                    out.append(f"    - 解説：{q.explanation}")
            out.append("")
    return "\n".join(out)


CSS = """
*{box-sizing:border-box}
body{font-family:"Hiragino Sans","Yu Gothic UI","Meiryo","Noto Sans JP",sans-serif;color:#1f2937;max-width:960px;margin:2rem auto;
padding:0 1rem;line-height:1.7;overflow-wrap:anywhere}
h1{font-size:1.5rem;border-bottom:3px solid #0017c1;padding-bottom:.3rem}
h2{font-size:1.25rem;margin-top:2.5rem;background:#e8f1fe;padding:.3rem .6rem}
h3{font-size:1.1rem;margin:2.2rem 0 .4rem;border-left:5px solid #0017c1;padding-left:.5rem}
.meta{color:#555;font-size:.88rem}
.badge{display:inline-block;font-size:.78rem;font-weight:normal;padding:0 .5rem;border-radius:9px;background:#eee;margin-left:.4rem}
.ctx{white-space:pre-wrap;background:#f3f4f6;padding:.6rem .8rem;border-radius:6px;font-size:.92rem}
.q{border:1px solid #d1d5db;border-radius:8px;margin:.8rem 0;padding:.8rem 1rem}
.qp{display:flex;gap:.6rem;font-weight:bold;margin-bottom:.5rem}
.qp span:last-child{white-space:pre-wrap;min-width:0}
.num{flex:none;color:#0017c1}
.sec{margin-top:.6rem;padding:.5rem .75rem;border-radius:6px;font-size:.94rem}
.lab{font-size:.8rem;font-weight:bold;color:#4b5563;margin-bottom:.15rem}
.ans{background:#f6f7f9}.key{background:#e8f1fe}.key .lab{color:#0017c1}.exp{border:1px solid #e5e7eb}
.txt{white-space:pre-wrap}
.sec p{margin:0 0 .3rem}.sec p:last-child{margin-bottom:0}
.sec ul{margin:.1rem 0 .4rem;padding-left:1.3em}.sec li{margin:.15rem 0}
.ok{color:#197a4b;font-weight:bold}.ng{color:#c0151b;font-weight:bold}
.tw{overflow-x:auto}
table{border-collapse:collapse;margin:.2rem 0;background:#fff}
th,td{border:1px solid #cbd0d8;padding:.3rem .6rem;vertical-align:top;text-align:left;font-size:.88rem;min-width:5.5rem}
th{background:#f6f6f6}
.memo{background:#fffbe6;border:1px solid #e6d58a;border-radius:6px;padding:.5rem .7rem;margin:.6rem 0}
.memo div{white-space:pre-wrap;font-size:.92rem}
@media print{body{margin:0;max-width:none}h2~h2{break-before:page}h3{break-after:avoid}.q{break-inside:avoid}
*{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""


def _table(head: list[str], rows: list[tuple[str, list[str]]]) -> str:
    th = "<tr><th></th>" + "".join(f"<th>{h(c)}</th>" for c in head) + "</tr>" if head else ""
    return "<div class='tw'><table>" + th + "".join(
        f"<tr><th>{h(r)}</th>" + "".join(f"<td>{h(v)}</td>" for v in cells) + "</tr>" for r, cells in rows) + "</table></div>"


def _grid(q: Question, value) -> str:
    """選択の表（grid）を「行・選んだもの」の表にする。"""
    lab = {c["key"]: c["label"] for c in q.columns}
    def name(k) -> str:
        return f"{k}：{lab[k]}" if lab.get(k, k) != k else str(k)
    return _table([], [(r, [name(value[r])]) for r in q.rows if value.get(r)])


def _answer_html(q: Question, value) -> str:
    """受講者の回答。表の設問は表のまま、ほかは入力した改行のまま出す。"""
    text = value_text(q, value)
    if not text:
        return "<span class='meta'>（未回答）</span>"
    if q.type == "grid_text" and isinstance(value, dict):
        rows = [(r, [str(value[r].get(c["key"]) or "—") for c in q.columns])
                for r in q.rows if isinstance(value.get(r), dict) and any(value[r].values())]
        return _table([c["label"] for c in q.columns], rows)
    if q.type == "grid" and isinstance(value, dict):
        return _grid(q, value)
    return f"<div class='txt'>{h(text)}</div>"


def _text_html(text: str) -> str:
    """答え・解説の文：「・」で始まる行は箇条書き、ほかの行は段落にする（画面の fbText と同じ）。"""
    out, ul = [], False
    for line in text.split("\n"):
        m = re.match(r"\s*[・•\-]\s*(.*)$", line)
        if ul and not m:
            out.append("</ul>")
        if m and not ul:
            out.append("<ul>")
        ul = bool(m)
        if m:
            out.append(f"<li>{h(m[1])}</li>")
        elif line.strip():
            out.append(f"<p>{h(line)}</p>")
    return "".join(out) + ("</ul>" if ul else "")


def _key_html(q: Question, text: str) -> str:
    if q.type == "grid_text" and (rows := grid_text_cells(q, text)):
        return _table([c["label"] for c in q.columns], rows)
    if q.type == "grid" and isinstance(q.answer, dict):
        return _grid(q, q.answer)
    return _text_html(text)


def participant_html(svc: Service, ev: dict, p: dict, generated: str) -> str:
    """受講者の解答を 1 枚の HTML にする（外部ファイルなし。IoC はリンクにしない）。"""
    ans = svc.answers_of(p["id"])
    subs = svc.submissions_of(p["id"])
    notes = svc.notes_of(p["id"])
    states = svc.states(ev)
    parts = [f"<!DOCTYPE html><html lang='ja'><head><meta charset='utf-8'><title>解答 {h(p['user_id'])}"
             f" {h(ev['name'])}</title><style>{CSS}</style></head><body>",
             f"<h1>{h(ev['name'])} 解答記録</h1>",
             f"<p class='meta'>ユーザID：{h(p['user_id'])}　出力日時：{h(generated)}</p>",
             "<p class='meta'>正解・解説は、講師が公開した演習のみ表示しています。"
             "記載の IP アドレス・URL にはアクセスしないでください。</p>"]
    for c in svc.event_courses(ev):
        exs = [e for e in c.exercises if (c.id, e.id) in ans or (c.id, e.id) in subs or (c.id, e.id) in notes]
        if not exs:
            continue
        parts.append(f"<h2>{h(c.title)}</h2>")
        for e in exs:
            st = states.get((c.id, e.id)) or svc._state_dict(ev, None)
            sub = subs.get((c.id, e.id))
            res = svc.ex_result(e, ans.get((c.id, e.id), {}), sub, revealed=st["revealed"])
            show = st["revealed"] or (ev["instant_feedback"] and sub and sub["status"] == "submitted")
            score = f"　正解を確認できた設問 {res['score']}/{res['total']}" if show and res["total"] else ""
            parts.append(f"<h3>{h(e.title)}<span class='badge'>{h(c.kind_label(e.kind))}</span>"
                         f"<span class='badge'>{h(res['p_label'] if show else ('提出済' if sub and sub['status'] == 'submitted' else '未提出'))}</span></h3>")
            if sub and sub["submitted_at"]:
                parts.append(f"<p class='meta'>提出：{h(fmt_time(sub['submitted_at']))}{h(score)}</p>")
            if e.context:
                parts.append(f"<div class='ctx'>{h(e.context)}</div>")
            for i, q in enumerate(e.questions, 1):
                a = ans.get((c.id, e.id), {}).get(q.id)
                mark, extra = "", ""
                if show:
                    m = res["marks"][q.id]
                    if q.id in res["soft"]:  # 文字の不一致は「不正解」と言い切らない。未回答は回答欄に出ている
                        if res["soft"][q.id] == "unmatched":
                            mark = "<span class='meta'>（自動判定では一致しませんでした。答えと見比べてください）</span>"
                    elif m is not None:
                        mark = f"<span class='{'ok' if m else 'ng'}'>{'○' if m else '×'}</span>"
                    elif not q.gradable:
                        mark = "<span class='meta'>（自動採点の対象外）</span>"
                    k = q.key()
                    if k["answer_text"]:
                        extra += f"<div class='sec key'><div class='lab'>答え</div>{_key_html(q, k['answer_text'])}</div>"
                    if q.explanation:
                        extra += f"<div class='sec exp'><div class='lab'>解説</div>{_text_html(q.explanation)}</div>"
                parts.append(f"<div class='q'><div class='qp'><span class='num'>Q{i}</span><span>{h(q.prompt)}</span></div>"
                             f"<div class='sec ans'><div class='lab'>回答 {mark}</div>"
                             f"{_answer_html(q, a['value'] if a else None)}</div>{extra}</div>")
            if notes.get((c.id, e.id)):
                parts.append(f"<div class='memo'><b>メモ</b><div>{h(notes[(c.id, e.id)])}</div></div>")
    parts.append("</body></html>")
    return "".join(parts)


def dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False)


__all__ = ["answers_csv", "answer_key_md", "participant_html", "DB"]
