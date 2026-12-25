"""管理画面からの設問データの編集：YAML に書き戻す。

ruamel.yaml の round-trip でコメント・並び・書き方（フロー形式・ブロック文字列）を保ったまま、
変更した項目だけを書き換える。演習・設問の追加・削除、ID・形式の変更はここではできない
（集めた回答との対応がずれるため。YAML を直接直す）。
"""
from __future__ import annotations

import hashlib
import io
import os
import tempfile
from pathlib import Path
from typing import Any

import yaml as pyyaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import LiteralScalarString, SingleQuotedScalarString

from .content import ContentError, Course, parse_course


def _yaml() -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.width = 100000  # 長い行を折り返さない
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def put(m: CommentedMap, key: str, value: Any) -> None:
    """キーを設定する。新しいキーを末尾に足すとき、最後のキーの後ろの空行・コメントは新しいキーの後ろへ移す
    （そのままだと「空行 → 新しいキー」の順になり、次の項目との区切りが崩れる）。"""
    if key in m or not len(m):
        m[key] = value
        return
    last = list(m.keys())[-1]
    tok = m.ca.items.get(last)
    m[key] = value
    if tok and len(tok) > 2 and tok[2] is not None:
        if isinstance(value, list) and value:
            # 値がリスト（ブロック形式）なら、空行は最後の要素の後ろに付ける
            seq = value if isinstance(value, CommentedSeq) else CommentedSeq(value)
            seq.ca.items[len(seq) - 1] = [tok[2], None]
            m[key] = seq
        else:
            m.ca.items[key] = [None, None, tok[2], None]
        tok[2] = None


def file_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _s(v: Any) -> str:
    return str(v if v is not None else "").replace("\r\n", "\n").strip()


def _scalar(text: str) -> Any:
    """複数行は | のブロックで書く。"""
    return LiteralScalarString(text + "\n") if "\n" in text else text


def _set_text(m: CommentedMap, key: str, new: str, cur: str, required: bool = False) -> None:
    new = _s(new)
    if new == _s(cur):
        return
    if not new and not required:
        m.pop(key, None)
    else:
        put(m, key, _scalar(new))


def _set_bool(m: CommentedMap, key: str, new: bool, cur: bool) -> None:
    if bool(new) == bool(cur):
        return
    if key in m or new:
        put(m, key, bool(new))


def _apply_fields(m: CommentedMap, q, d: dict) -> None:
    """fields の欄：見出し・正解・別解・正規表現など（欄の追加・削除と id の変更はしない）。"""
    fmap = {str(fm.get("id")): fm for fm in (m.get("fields") or [])}
    for f in q.fields:
        fd = dict(d.get(f.id) or {})
        if not fd:
            continue
        fm = fmap[f.id]
        _set_text(fm, "label", fd.pop("label", f.prompt), f.prompt, required=True)
        if "auto_grade" in fd:  # 既定は「採点する」なので、外すときだけ auto_grade: false を書く
            on = bool(fd.pop("auto_grade"))
            if on != bool(fm.get("auto_grade", True)):
                if on:
                    fm.pop("auto_grade", None)
                else:
                    put(fm, "auto_grade", False)
        fd.pop("prompt", None)
        _apply_question(fm, f, fd)


def _apply_question(m: CommentedMap, q, d: dict) -> None:
    _set_text(m, "prompt", d.get("prompt", q.prompt), q.prompt, required=True)
    # 選択肢の文言（{記号: 文言} の形のときだけ。リストの形は記号＝文言なので変えない）
    opts = d.get("options") or {}
    if isinstance(m.get("options"), dict):
        for o in q.options:
            if o["key"] in opts and _s(opts[o["key"]]) and _s(opts[o["key"]]) != o["label"]:
                k = next(k for k in m["options"] if str(k) == o["key"])
                m["options"][k] = _s(opts[o["key"]])
    if q.type == "fields" and isinstance(d.get("fields"), dict):
        _apply_fields(m, q, d["fields"])
    if "answer" in d and q.type != "fields":
        a = d["answer"]
        if q.type == "single":
            a = _s(a) or None
        elif q.type == "multi":
            a = [str(x) for x in (a or [])] or None
        elif q.type == "grid":
            a = {str(r): str(v) for r, v in (a or {}).items() if _s(v)} or None
        else:
            a = _s(a) or None
        cur = q.answer
        if q.type in ("single", "short", "long", "grid_text") and cur is not None:
            cur = _s(cur)
        if q.type == "multi" and cur is not None:
            cur = [str(x) for x in cur]
        if q.type == "grid" and isinstance(cur, dict):
            cur = {str(r): str(v) for r, v in cur.items()}
        if a != cur:
            if a is None:
                m.pop("answer", None)
            elif q.type == "single":
                # 記号が数字だけのとき、元の型（int）に合わせる
                keys = {str(k): k for k in (m.get("options") or {})} if isinstance(m.get("options"), dict) else {}
                put(m, "answer", keys.get(a, a))
            elif isinstance(a, str):
                put(m, "answer", _scalar(a))
            else:
                put(m, "answer", a)
    if "accept" in d and q.type in ("short", "long", "grid_text"):  # long・grid_text は表示のみ
        acc = [_s(x) for x in (d.get("accept") or []) if _s(x)]
        if acc != q.accept:
            if acc:
                put(m, "accept", acc)
            else:
                m.pop("accept", None)
    if "pattern" in d and q.type == "short":
        pats = [str(x).strip() for x in (d.get("pattern") or []) if str(x).strip()]
        cur = m.get("pattern")
        cur = [str(x) for x in (cur if isinstance(cur, list) else [cur] if cur else [])]
        if pats != cur:
            if pats:
                # 正規表現は ? や [ を含むので、必ず引用符で囲む（フロー形式の中でも壊れないように）
                put(m, "pattern", [SingleQuotedScalarString(p) for p in pats])
            else:
                m.pop("pattern", None)
    if "auto_grade" in d:
        _set_bool(m, "auto_grade", d["auto_grade"], m.get("auto_grade", False))
    if "explanation" in d:
        _set_text(m, "explanation", d["explanation"], q.explanation)
    if "placeholder" in d:
        _set_text(m, "placeholder", d["placeholder"], q.placeholder)
    if "input_hint" in d:
        _set_text(m, "input_hint", d["input_hint"], q.input_hint)
    if "volatile" in d:
        _set_bool(m, "volatile", d["volatile"], q.volatile)
    if q.type == "short":
        for k in ("multiline", "items"):
            if k in d:
                _set_bool(m, k, d[k], getattr(q, k))
    if "review" in d and q.reviewable and bool(d["review"]) != q.review:
        put(m, "review", bool(d["review"]))  # 演習の review: true を設問だけ外すときは review: false を書く
    if "note" in d:
        _set_text(m, "note", d["note"], m.get("note", ""))


def _apply_exercise(m: CommentedMap, e, d: dict) -> None:
    _set_text(m, "title", d.get("title", e.title), e.title, required=True)
    if "minutes" in d:
        try:
            mins = int(d["minutes"] or 0)
        except (TypeError, ValueError):
            raise ContentError("目安時間は整数で入力してください")
        if mins != e.minutes:
            put(m, "minutes", mins)
    for k in ("context", "note"):
        if k in d:
            _set_text(m, k, d[k], getattr(e, k))
    # ヒント：既存の編集と末尾への追加（削除はしない。公開済みヒントの番号がずれるため）
    if "hints" in d:
        hs = m.get("hints")
        new = [h for h in (d.get("hints") or []) if isinstance(h, dict)]
        for i, h in enumerate(new):
            title, body, vol = _s(h.get("title")), _s(h.get("body")), bool(h.get("volatile"))
            if i < len(e.hints):
                old = e.hints[i]
                if (title or old["title"]) == old["title"] and body == old["body"] and vol == old["volatile"]:
                    continue
                item = hs[i]
                if isinstance(item, str):
                    item = CommentedMap()
                    hs[i] = item
                    if not title:
                        title = old["title"]
                if title:
                    item["title"] = title
                item["body"] = _scalar(body)
                _set_bool(item, "volatile", vol, item.get("volatile", False))
            elif body:
                if hs is None:
                    hs = []; put(m, "hints", hs)
                item = CommentedMap()
                item["title"] = title or f"ヒント{i + 1}"
                item["body"] = _scalar(body)
                if vol:
                    item["volatile"] = True
                hs.append(item)
    qmap = {str(qm.get("id")): qm for qm in (m.get("questions") or [])}
    for q in e.questions:
        if q.id in (d.get("questions") or {}):
            _apply_question(qmap[q.id], q, d["questions"][q.id])


def edit_exercise(path: Path, course: Course, ex_id: str, data: dict, base_hash: str | None) -> tuple[str, Course]:
    """演習 ex_id を data の内容で書き換えた YAML の文字列と、その検証結果の講座を返す（書き込まない）。"""
    src = path.read_text(encoding="utf-8")
    if base_hash and base_hash != file_hash(src):
        raise ContentError("ほかの人（またはファイルの直接編集）で設問データが更新されています。画面を開き直してから編集してください")
    y = _yaml()
    doc = y.load(src)
    e = course.exercise(ex_id)
    em = next((x for x in doc.get("exercises") or [] if str(x.get("id")) == ex_id), None)
    if not e or em is None:
        raise ContentError(f"演習 {ex_id} が見つかりません")
    _apply_exercise(em, e, data)
    out = io.StringIO()
    y.dump(doc, out)
    text = out.getvalue()
    new = parse_course(pyyaml.safe_load(text), path.name)  # 読み込みと同じ検証
    bad = [w for w in new.warnings if f"/{ex_id}." in w and "正規表現として正しくありません" in w]
    if bad:
        raise ContentError(" / ".join(bad))
    if new.id != course.id:
        raise ContentError("講座IDは変更できません")
    ne = new.exercise(ex_id)
    if not ne or [q.id for q in ne.questions] != [q.id for q in e.questions]:
        raise ContentError("設問の構成が変わっています（画面からは変更できません）")
    return text, new


def write_atomic(path: Path, text: str, backup_dir: Path, stamp: str) -> Path:
    """前の内容を backup_dir に残してから、一時ファイル＋rename で置き換える。"""
    backup_dir.mkdir(parents=True, exist_ok=True)
    bk = backup_dir / f"{path.stem}.{stamp}{path.suffix}"
    bk.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o664)  # サーバの配置ユーザ（同じグループ）からも書き換えられるように
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return bk


# ------------------------------------------------------------------ 講座（解答フォーム）の新規作成・アップロード

MAX_UPLOAD = 2 * 1024 * 1024  # アップロードする YAML の上限（バイト）


def check_course_text(text: str, name: str) -> Course:
    """YAML の文字列を、読み込みと同じ規則で検査して講座を返す。正しくない正規表現も誤りにする。"""
    try:
        data = pyyaml.safe_load(text)
    except pyyaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f"（{mark.line + 1} 行目付近）" if mark else ""
        raise ContentError(f"YAML として読めません{where}：{getattr(e, 'problem', None) or e}")
    if not isinstance(data, dict):
        raise ContentError("YAML の一番上は「course:」「title:」「exercises:」などの項目にしてください")
    c = parse_course(data, name)
    bad = [w for w in c.warnings if "正規表現として正しくありません" in w]
    if bad:
        raise ContentError(" / ".join(bad))
    return c


def decode_upload(raw: bytes) -> str:
    if len(raw) > MAX_UPLOAD:
        raise ContentError(f"ファイルが大きすぎます（上限 {MAX_UPLOAD // 1024 // 1024} MB）")
    try:
        return raw.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise ContentError("文字コードを UTF-8 にして保存してください（Shift_JIS などは読めません）")


def from_template(src: str, course_id: str, title: str, version: str, order: int, description: str | None) -> str:
    """ひな形（または複製元の講座）の YAML の、講座ID・名前・版・並び順・説明だけを書き換えた文字列を返す。
    コメントと書き方はそのまま残す。"""
    y = _yaml()
    doc = y.load(src)
    if not isinstance(doc, CommentedMap):
        raise ContentError("ひな形の YAML が読めません")
    vals: list[tuple[str, Any]] = [("course", course_id), ("title", title), ("order", order), ("version", version)]
    if description is not None:
        vals.append(("description", LiteralScalarString(description.rstrip("\n") + "\n") if "\n" in description else description))
    for i, (k, v) in enumerate(vals):
        if k in doc:
            doc[k] = v
        else:  # ないときは、exercises の後ろではなく先頭の項目の並びに入れる
            doc.insert(min(i, len(doc)), k, v)
    out = io.StringIO()
    y.dump(doc, out)
    return out.getvalue()


def write_new(path: Path, text: str) -> None:
    """新しいファイルを作る（同じ名前のファイルがあれば作らない）。"""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o664)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, 0o664)
