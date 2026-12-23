"""設問データ（content/*.yaml）の読み込み・検証・採点。

設問は YAML を唯一の元データとし、画面のコードには書かない。
1 ファイル = 1 トレーニング（講座）。ファイル名は任意だが course と合わせることを推奨。
"""
from __future__ import annotations

import functools
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# 演習の種類（YAML の kinds で上書き・追加できる）
DEFAULT_KINDS = [
    {"id": "mini", "label": "ミニ演習"},
    {"id": "challenge", "label": "チャレンジ"},
    {"id": "handson", "label": "ハンズオン"},
    {"id": "final", "label": "総合演習"},
]
QUESTION_TYPES = {"single", "multi", "grid", "grid_text", "short", "long", "fields"}
MODES = {"form": "フォームで回答", "self_check": "解答スライドで自己確認", "demo": "講師デモ（回答は任意）"}
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class ContentError(Exception):
    pass


def _opts(raw: Any) -> list[dict]:
    """options / columns を [{key, label}] にそろえる。リストなら値そのものがキー。"""
    if raw is None:
        return []
    if isinstance(raw, dict):
        return [{"key": str(k), "label": str(v) if v is not None else str(k)} for k, v in raw.items()]
    if isinstance(raw, list):
        bad = [v for v in raw if isinstance(v, (dict, list))]
        if bad:  # [{key: a, label: A}] のような書き方は読めない（辞書 {a: A} か、文字のリストで書く）
            raise ContentError(f"options/columns の項目は文字で書いてください（記号と表示を分けるときは {{記号: 表示}} の辞書）: {bad[0]!r}")
        return [{"key": str(v), "label": str(v)} for v in raw]
    raise ContentError(f"options/columns はリストか辞書で書いてください: {raw!r}")


ITEMS_HINT = "複数ある場合はカンマ（,）で区切って入力（順不同、改行でも可）"


@dataclass
class Question:
    id: str
    type: str
    prompt: str
    options: list[dict] = field(default_factory=list)  # single/multi
    rows: list[str] = field(default_factory=list)  # grid/grid_text
    columns: list[dict] = field(default_factory=list)  # grid/grid_text
    fields: list["Question"] = field(default_factory=list)  # fields：見出し付きの欄（それぞれ short の設問として扱う）
    answer: Any = None
    accept: list[str] = field(default_factory=list)  # short の別解
    pattern: list[str] = field(default_factory=list)  # short の正規表現（回答全体と一致すれば正解）
    multiline: bool = False  # short を複数行の入力欄にする
    items: bool = False  # short で複数の値を答えさせる（改行・カンマ等で区切り、順不同で正解の集合と比べる）
    auto_grade: bool = False
    explanation: str = ""
    volatile: bool = False
    placeholder: str = ""
    input_hint: str = ""  # 入力欄の下に常に出す書き方の案内（区切り方など）。items は未設定でも標準の文を出す
    gradable: bool = False  # 検証の結果、自動採点できるか
    review: bool = False  # 講師が ○／× を付ける設問（要採点）。管理画面から変更できる

    @property
    def reviewable(self) -> bool:
        """講師の採点（要採点）の対象にできるか：自動採点しない記述式。"""
        return not self.gradable and self.type in ("short", "long", "grid_text", "fields")

    def public(self) -> dict:
        """受講者に送ってよい情報（正解・解説は含めない）。"""
        d = {"id": self.id, "type": self.type, "prompt": self.prompt}
        if self.options:
            d["options"] = self.options
        if self.rows:
            d["rows"] = self.rows
        if self.columns:
            d["columns"] = self.columns
        if self.placeholder:
            d["placeholder"] = self.placeholder
        hint = self.input_hint or (ITEMS_HINT if self.items else "")
        if hint:
            d["input_hint"] = hint
        if self.type == "short" and (self.multiline or self.items):
            d["multiline"] = True
        if self.fields:
            d["fields"] = [{**f.public(), "label": f.prompt} for f in self.fields]
        d["graded"] = self.gradable
        return d

    def key(self) -> dict:
        """正解・解説（公開後または講師用）。"""
        return {"answer": self.answer, "accept": self.accept, "pattern": self.pattern, "explanation": self.explanation,
                "answer_text": answer_text(self)}


@dataclass
class Exercise:
    id: str
    kind: str
    title: str
    chapter: str = ""
    slide_anchor: str = ""
    minutes: int = 0
    mode: str = "form"
    context: str = ""
    note: str = ""
    images: list[str] = field(default_factory=list)
    hints: list[dict] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    order: int = 0

    @property
    def volatile(self) -> bool:
        return any(q.volatile for q in self.questions) or any(h.get("volatile") for h in self.hints)

    def question(self, qid: str) -> Question | None:
        return next((q for q in self.questions if q.id == qid), None)


@dataclass
class Course:
    id: str
    title: str
    version: str
    description: str
    kinds: list[dict]
    exercises: list[Exercise]
    source: str
    warnings: list[str] = field(default_factory=list)
    order: int = 100

    def exercise(self, ex_id: str) -> Exercise | None:
        return next((e for e in self.exercises if e.id == ex_id), None)

    def kind_label(self, kind: str) -> str:
        return next((k["label"] for k in self.kinds if k["id"] == kind), kind)


def _patterns(raw: Any, where: str, warns: list[str]) -> list[str]:
    """pattern（正規表現。1つでも、リストでもよい）。書き間違いは警告して外す。"""
    if raw is None:
        return []
    out = []
    for p in (raw if isinstance(raw, list) else [raw]):
        p = str(p).strip()
        if not p:
            continue
        try:
            _compile(p)
        except re.error as e:
            warns.append(f"{where}: pattern {p!r} は正規表現として正しくありません（{e}）。この pattern は使いません")
            continue
        out.append(p)
    return out


@functools.lru_cache(maxsize=2048)
def _compile(p: str) -> re.Pattern:
    return re.compile(p, re.IGNORECASE)


def _parse_question(raw: dict, where: str, warns: list[str]) -> Question:
    if not isinstance(raw, dict):
        raise ContentError(f"{where}: 設問は辞書で書いてください")
    qid = str(raw.get("id", ""))
    if not ID_RE.match(qid):
        raise ContentError(f"{where}: 設問 id が不正です: {qid!r}")
    where = f"{where}.{qid}"
    qtype = raw.get("type")
    if qtype not in QUESTION_TYPES:
        raise ContentError(f"{where}: type は {sorted(QUESTION_TYPES)} のいずれか: {qtype!r}")
    unknown = set(raw) - {"id", "type", "prompt", "options", "rows", "columns", "answer", "accept",
                          "auto_grade", "explanation", "volatile", "placeholder", "note", "review", "pattern",
                          "multiline", "items", "input_hint", "fields"}
    if unknown:
        warns.append(f"{where}: 不明な項目 {sorted(unknown)}（無視します）")
    q = Question(
        id=qid, type=qtype, prompt=str(raw.get("prompt", "")).strip(),
        options=_opts(raw.get("options")), rows=[str(r) for r in (raw.get("rows") or [])],
        columns=_opts(raw.get("columns")), answer=raw.get("answer"),
        accept=[str(a) for a in (raw.get("accept") or [])],
        pattern=_patterns(raw.get("pattern"), where, warns),
        multiline=bool(raw.get("multiline", False)), items=bool(raw.get("items", False)),
        auto_grade=bool(raw.get("auto_grade", False)), explanation=str(raw.get("explanation") or "").strip(),
        volatile=bool(raw.get("volatile", False)), placeholder=str(raw.get("placeholder") or ""),
        input_hint=str(raw.get("input_hint") or "").strip(),
    )
    if not q.prompt:
        raise ContentError(f"{where}: prompt がありません")
    if q.pattern and qtype != "short":
        warns.append(f"{where}: pattern は short だけで使えます（無視します）")
        q.pattern = []
    if (q.multiline or q.items) and qtype != "short":
        warns.append(f"{where}: multiline・items は short だけで使えます（無視します）")
        q.multiline = q.items = False
    if qtype == "fields":
        q.fields = _parse_fields(raw.get("fields"), q.auto_grade, where, warns)
        if raw.get("answer") is not None or raw.get("accept"):
            warns.append(f"{where}: fields の answer・accept は欄ごとに書いてください（設問の分は無視します）")
        q.answer, q.accept = None, []
    elif raw.get("fields"):
        warns.append(f"{where}: fields は type: fields だけで使えます（無視します）")
    if qtype in ("single", "multi") and len(q.options) < 2:
        raise ContentError(f"{where}: {qtype} には options が2つ以上必要です")
    if qtype in ("grid", "grid_text") and (not q.rows or not q.columns):
        raise ContentError(f"{where}: {qtype} には rows と columns が必要です")
    if len({o["key"] for o in q.options}) != len(q.options):
        raise ContentError(f"{where}: options のキーが重複しています")

    # 自動採点できるかを確かめる（できなければ警告して採点対象から外す）
    if q.auto_grade:
        keys = {o["key"] for o in q.options}
        cols = {c["key"] for c in q.columns}
        ok, why = True, ""
        if qtype == "single":
            ok = q.answer is not None and str(q.answer) in keys
            why = f"answer {q.answer!r} が options のキーにありません"
        elif qtype == "multi":
            ok = isinstance(q.answer, list) and all(str(a) in keys for a in q.answer)
            why = f"answer は options のキーのリストにしてください: {q.answer!r}"
        elif qtype == "grid":
            ok = (isinstance(q.answer, dict) and set(map(str, q.answer)) == set(q.rows)
                  and all(str(v) in cols for v in q.answer.values()))
            why = "answer は {行: 列のキー} で全行を書いてください"
        elif qtype == "short":
            ok = (q.answer is not None and str(q.answer).strip() != "") or bool(q.pattern)
            why = "answer も pattern もありません"
        elif qtype == "fields":
            ok, why = any(f.gradable for f in q.fields), "採点できる欄がありません"
        else:
            ok, why = False, f"{qtype} は自動採点できません"
        if ok:
            q.gradable = True
        else:
            warns.append(f"{where}: auto_grade: true ですが採点しません（{why}）")
    if raw.get("review"):
        if q.reviewable:
            q.review = True
        else:
            warns.append(f"{where}: review: true は自動採点しない記述式（short/long/grid_text/fields）だけに付けられます（無視します）")
    return q


def _parse_fields(raw: Any, auto: bool, where: str, warns: list[str]) -> list[Question]:
    """fields の欄。書き方は short と同じで、設問文の代わりに label を書く。
    設問が auto_grade: true なら各欄も採点する（欄に auto_grade: false を書くと、その欄は採点しない）。"""
    if not isinstance(raw, list) or len(raw) < 2:
        raise ContentError(f"{where}: fields には欄を2つ以上書いてください")
    out = []
    for f in raw:
        if not isinstance(f, dict) or not str(f.get("label") or "").strip():
            raise ContentError(f"{where}: fields の各欄には id と label が必要です")
        rest = {k: v for k, v in f.items() if k not in ("label", "type", "prompt")}
        out.append(_parse_question({**rest, "type": "short", "prompt": f["label"],
                                    "auto_grade": auto and bool(f.get("auto_grade", True))}, where, warns))
    if len({f.id for f in out}) != len(out):
        raise ContentError(f"{where}: fields の id が重複しています")
    return out


def _parse_exercise(raw: dict, course_id: str, kinds: set[str], order: int, warns: list[str]) -> Exercise:
    if not isinstance(raw, dict):
        raise ContentError(f"{course_id}: 演習は辞書で書いてください")
    eid = str(raw.get("id", ""))
    if not ID_RE.match(eid):
        raise ContentError(f"{course_id}: 演習 id が不正です: {eid!r}")
    where = f"{course_id}/{eid}"
    kind = raw.get("kind")
    if kind not in kinds:
        raise ContentError(f"{where}: kind は {sorted(kinds)} のいずれか: {kind!r}")
    mode = raw.get("mode", "form")
    if mode not in MODES:
        raise ContentError(f"{where}: mode は {sorted(MODES)} のいずれか: {mode!r}")
    hints = []
    for i, h in enumerate(raw.get("hints") or []):
        if isinstance(h, str):
            h = {"body": h}
        hints.append({"title": str(h.get("title") or f"ヒント{i + 1}"), "body": str(h.get("body") or "").strip(),
                      "volatile": bool(h.get("volatile", False))})
    qs_raw = raw.get("questions") or []
    if not qs_raw:
        warns.append(f"{where}: 設問がありません")
    qs = [_parse_question(q, where, warns) for q in qs_raw]
    if raw.get("review"):  # 演習に付けると、その演習の記述式をすべて要採点にする（設問の review: false で除外）
        for q, qr in zip(qs, qs_raw):
            if q.reviewable and qr.get("review", True):
                q.review = True
    if len({q.id for q in qs}) != len(qs):
        raise ContentError(f"{where}: 設問 id が重複しています")
    try:
        minutes = int(raw.get("minutes") or 0)
    except (TypeError, ValueError):
        raise ContentError(f"{where}: minutes は整数にしてください")
    return Exercise(
        id=eid, kind=kind, title=str(raw.get("title") or eid), chapter=str(raw.get("chapter") or ""),
        slide_anchor=str(raw.get("slide_anchor") or ""), minutes=minutes, mode=mode,
        context=str(raw.get("context") or "").strip(), note=str(raw.get("note") or "").strip(),
        images=[str(i) for i in (raw.get("images") or [])], hints=hints, questions=qs, order=order,
    )


def parse_course(data: Any, source: str = "") -> Course:
    if not isinstance(data, dict):
        raise ContentError(f"{source}: YAML の最上位は辞書にしてください")
    cid = str(data.get("course", ""))
    if not ID_RE.match(cid):
        raise ContentError(f"{source}: course（講座ID）が不正です: {cid!r}")
    warns: list[str] = []
    kinds = DEFAULT_KINDS
    if data.get("kinds"):
        kinds = []
        for k in data["kinds"]:
            if isinstance(k, str):
                k = {"id": k, "label": next((d["label"] for d in DEFAULT_KINDS if d["id"] == k), k)}
            kinds.append({"id": str(k["id"]), "label": str(k.get("label") or k["id"])})
    kind_ids = {k["id"] for k in kinds}
    exs = [_parse_exercise(e, cid, kind_ids, i, warns) for i, e in enumerate(data.get("exercises") or [])]
    if len({e.id for e in exs}) != len(exs):
        dup = sorted({e.id for e in exs if sum(x.id == e.id for x in exs) > 1})
        raise ContentError(f"{cid}: 演習 id が重複しています: {dup}")
    # 使われていない種類はタブに出さない
    used = {e.kind for e in exs}
    kinds = [k for k in kinds if k["id"] in used]
    return Course(id=cid, title=str(data.get("title") or cid), version=str(data.get("version") or ""),
                  description=str(data.get("description") or "").strip(), kinds=kinds, exercises=exs,
                  source=source, warnings=warns,
                  order=int(data.get("order") or 100))


class ContentStore:
    """content ディレクトリの全講座。reload() で読み直す（失敗した講座は errors に入り、前回の内容を保つ）。"""

    def __init__(self, directory: str | os.PathLike):
        self.dir = Path(directory)
        self.courses: dict[str, Course] = {}
        self.errors: dict[str, str] = {}

    def reload(self) -> None:
        courses: dict[str, Course] = {}
        errors: dict[str, str] = {}
        for path in sorted(self.dir.glob("*.y*ml")):
            if path.name.startswith("_"):
                continue  # _ で始まるファイルは下書き・テンプレート扱い
            try:
                with open(path, encoding="utf-8") as f:
                    c = parse_course(yaml.safe_load(f), path.name)
                if c.id in courses:
                    raise ContentError(f"{path.name}: course {c.id!r} が {courses[c.id].source} と重複しています")
                courses[c.id] = c
            except (ContentError, yaml.YAMLError, OSError) as e:
                errors[path.name] = str(e)
                old = next((c for c in self.courses.values() if c.source == path.name), None)
                if old:
                    courses[old.id] = old
        self.courses = dict(sorted(courses.items(), key=lambda kv: (kv[1].order, kv[0])))
        self.errors = errors

    def get(self, cid: str) -> Course | None:
        return self.courses.get(cid)


# ------------------------------------------------------------------ 採点

# マスク表記を元に戻す規則。[.] だけでなく、書き方の違い（{.}・[dot]・h**p）と、かっこの打ち間違い（[.:・[.・.]）も戻す
_DEFANG = [(re.compile(p), r) for p, r in [
    (r"h(?:xx|\*\*)p", "http"),
    (r"[\[({<]\s*(?:\.|dot)\s*[\])}>]", "."),
    (r"\[\s*\.\s*[:;,]?", "."),
    (r"(?<=[a-z0-9])\.\s*\]", "."),
    (r"[\[({<]\s*(:(?://)?|//?)\s*[\])}>]", r"\1"),
    (r"\[\s*:(?=\s*//)|:\s*\](?=\s*//)", ":"),
    (r"[\[({<]\s*(?:@|at)\s*[\])}>]", "@"),
]]


def refang(t: str) -> str:
    for p, r in _DEFANG:
        t = p.sub(r, t)
    return t


def normalize(s: Any) -> str:
    """短文の比較用：全角半角・大文字小文字・空白・末尾のドット・マスク表記の揺れをそろえる。"""
    t = unicodedata.normalize("NFKC", str(s or "")).strip().lower()
    t = refang(t)
    t = re.sub(r"\s+", "", t)
    return t.rstrip(".。")


_ITEM_SEP = re.compile(r"[\s,、，;；]+")


def split_items(s: Any) -> frozenset[str]:
    """複数の値の回答を、改行・空白・カンマ・読点・セミコロンで区切って正規化した集合にする（順不同・重複は1つ）。"""
    t = unicodedata.normalize("NFKC", str(s or ""))
    return frozenset(x for x in (normalize(p) for p in _ITEM_SEP.split(t)) if x)


def normalize_light(s: Any) -> str:
    """normalize と同じだが、空白は消さずに1つにそろえる（正規表現で単語の区切りを使えるように）。"""
    t = unicodedata.normalize("NFKC", str(s or "")).strip().lower()
    t = refang(t)
    t = re.sub(r"\s+", " ", t)
    return t.rstrip(".。")


def grade(q: Question, value: Any) -> bool | None:
    """自動採点。採点しない設問・未回答は None。"""
    if not q.gradable or value in (None, "", [], {}):
        return None
    if q.type == "single":
        return str(value) == str(q.answer)
    if q.type == "multi":
        return isinstance(value, list) and set(map(str, value)) == set(map(str, q.answer))
    if q.type == "grid":
        if not isinstance(value, dict):
            return False
        return all(str(value.get(r, "")) == str(q.answer[r]) for r in q.rows)
    if q.type == "fields":
        # 採点する欄がすべて正解なら正解
        return isinstance(value, dict) and all(grade(f, value.get(f.id)) for f in q.fields if f.gradable)
    if q.type == "short":
        # 複数行の回答は、行をカンマでつないだ1行として扱う（「a\nb」→「a,b」）
        lines = [ln.strip() for ln in str(value).splitlines() if ln.strip()]
        v = normalize(",".join(lines))
        refs = [a for a in [q.answer, *q.accept] if a is not None and str(a).strip()]
        if q.items:
            got = split_items(value)
            if got and any(got == split_items(a) for a in refs):
                return True
        elif any(v == normalize(a) for a in refs):
            return True
        if q.pattern:
            # 正規表現は「空白を除いた形」と「空白を1つにそろえた形」の両方で、回答全体との一致を見る
            forms = {v, normalize_light(", ".join(lines))}
            return any(_compile(p).fullmatch(f) for p in q.pattern for f in forms if len(f) <= 2000)
        return False
    return None


def field_marks(q: Question, ans: dict | None) -> dict[str, bool | None] | None:
    """fields の欄ごとの正誤（採点しない欄は None）。講師が手動で判定した設問・fields 以外は None。"""
    if q.type != "fields" or not q.gradable or (ans and ans.get("manual") is not None):
        return None
    v = (ans or {}).get("value")
    v = v if isinstance(v, dict) else {}
    return {f.id: bool(grade(f, v.get(f.id))) if f.gradable else None for f in q.fields}


def soft_miss(q: Question, ans: dict | None, mark: bool | None) -> str:
    """自動採点の × のうち、受講者に「不正解」と言い切らないもの。
    unanswered：未回答 ／ unmatched：入力した文字が一致しない（打ち間違いや書き方の違いかもしれない）。
    選択式の誤答と、講師が付けた × は対象外（空文字を返す）。"""
    if mark is not False or (ans and ans.get("manual") is not None):
        return ""
    if not is_answered((ans or {}).get("value")):
        return "unanswered"
    return "unmatched" if q.type in ("short", "fields") else ""


def answer_text(q: Question) -> str:
    """正解を人が読める文にする（講師用一覧・公開後の表示用）。"""
    if q.type == "fields":
        return "\n".join(f"{f.prompt}：{t}" for f in q.fields if (t := answer_text(f)))
    a = q.answer
    if a is None:
        return ""
    lab = {o["key"]: o["label"] for o in q.options}
    if q.type == "single":
        k = str(a)
        return f"{k}：{lab[k]}" if k in lab and lab[k] != k else k
    if q.type == "multi" and isinstance(a, list):
        return "、".join(str(x) for x in a)
    if q.type == "grid" and isinstance(a, dict):
        return " ／ ".join(f"{r} → {v}" for r, v in a.items())
    s = str(a)
    if q.accept:
        s += "（別解：" + "、".join(q.accept) + "）"
    return s


def value_text(q: Question, value: Any) -> str:
    """受講者の回答を人が読める文にする。"""
    if value in (None, "", [], {}):
        return ""
    lab = {o["key"]: o["label"] for o in q.options}
    if q.type == "single":
        k = str(value)
        return f"{k}：{lab[k]}" if k in lab and lab[k] != k else k
    if q.type == "multi" and isinstance(value, list):
        return "、".join(f"{k}：{lab.get(k, k)}" if lab.get(k, k) != k else k for k in map(str, value))
    if q.type == "fields" and isinstance(value, dict):
        return "\n".join(f"{f.prompt}：{value.get(f.id) or '（未入力）'}" for f in q.fields) if is_answered(value) else ""
    if q.type in ("grid", "grid_text") and isinstance(value, dict):
        if q.type == "grid":
            return " ／ ".join(f"{r} → {value.get(r, '')}" for r in q.rows if value.get(r))
        parts = []
        for r in q.rows:
            cells = value.get(r) or {}
            if isinstance(cells, dict) and any(cells.values()):
                parts.append(f"{r}：" + "、".join(f"{c['label']}={cells.get(c['key'], '')}" for c in q.columns))
        return "\n".join(parts)
    return str(value)


def sanitize_value(q: Question, value: Any) -> Any:
    """受講者から届いた値を設問の形にそろえる（不正な値は捨てる）。"""
    limit = 20000
    if value is None:
        return None
    if q.type == "single":
        v = str(value)
        return v if v in {o["key"] for o in q.options} else None
    if q.type == "multi":
        keys = [o["key"] for o in q.options]
        vals = set(map(str, value)) if isinstance(value, list) else set()
        return [k for k in keys if k in vals]
    if q.type == "grid":
        if not isinstance(value, dict):
            return {}
        cols = {c["key"] for c in q.columns}
        return {r: str(value[r]) for r in q.rows if str(value.get(r, "")) in cols}
    if q.type == "grid_text":
        if not isinstance(value, dict):
            return {}
        out = {}
        for r in q.rows:
            cells = value.get(r)
            if isinstance(cells, dict):
                out[r] = {c["key"]: str(cells.get(c["key"]) or "")[:2000] for c in q.columns}
        return out
    if q.type == "fields":
        if not isinstance(value, dict):
            return {}
        return {f.id: str(value[f.id])[:2000] for f in q.fields if str(value.get(f.id) or "").strip()}
    return str(value)[:limit]


def is_answered(value: Any) -> bool:
    if value in (None, "", [], {}):
        return False
    if isinstance(value, dict):
        return any(is_answered(v) for v in value.values())
    if isinstance(value, str):
        return value.strip() != ""
    return True


# ------------------------------------------------------------------ CLI（検証）

def main(argv: list[str]) -> int:
    """python -m app.content [content_dir]  … YAML を検証して結果を表示する。"""
    d = argv[1] if len(argv) > 1 else os.environ.get("CONTENT_DIR", "content")
    store = ContentStore(d)
    store.reload()
    for c in store.courses.values():
        nq = sum(len(e.questions) for e in c.exercises)
        ng = sum(q.gradable for e in c.exercises for q in e.questions)
        nv = sum(e.volatile for e in c.exercises)
        print(f"OK  {c.source}: {c.id}「{c.title}」 版 {c.version} 演習 {len(c.exercises)} 設問 {nq}"
              f"（自動採点 {ng}） 講座前確認 {nv} 演習")
        for k in c.kinds:
            print(f"      {k['label']}: {sum(e.kind == k['id'] for e in c.exercises)}")
        for w in c.warnings:
            print(f"    警告 {w}")
    for name, err in store.errors.items():
        print(f"NG  {name}: {err}")
    return 1 if store.errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
