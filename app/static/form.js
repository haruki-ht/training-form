// 演習の回答フォームを描画する（受講者画面と管理者のプレビューで共用）。
// 文字列はすべて textContent で入れ、HTML として解釈しない（IoC をリンクにしない）。
"use strict";

function el(tag, attrs, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return e;
}

const STATUS = {none: "未着手", draft: "入力中", submitted: "提出済", correct: "正解", partial: "一部正解", wrong: "不正解", checked: "確認済み"};
function badge(status, text) { return el("span", {class: `badge b-${status}`, text: text || STATUS[status] || status}); }

// data: /api/p/ex の応答。onChange(values) は入力のたびに呼ばれる。
function renderExercise(root, data, onChange) {
  root.replaceChildren();
  const values = JSON.parse(JSON.stringify(data.values || {}));
  const disabled = !data.editable || data.submitted;
  const changed = () => onChange && onChange(values);

  const head = el("div", {class: "ex-head"},
    el("h2", {text: data.title}),
    data.kind_label && el("span", {class: "badge", text: data.kind_label}),
    data.minutes ? el("span", {class: "badge", text: `目安 ${data.minutes} 分`}) : null,
    data.mode !== "form" ? el("span", {class: "badge b-partial", text: data.mode_label}) : null);
  root.append(head);
  if (data.context) root.append(el("pre", {class: "ctx", text: data.context}));
  for (const src of data.images || []) root.append(el("p", {}, el("img", {src: "/content-assets/" + src, alt: "", style: "max-width:100%"})));
  for (const h of data.hints || []) root.append(el("div", {class: "hint"}, el("b", {text: h.title}), el("pre", {text: h.body})));
  if (data.feedback && data.total) {
    root.append(el("p", {class: "flash"}, `正解を確認できた設問：${data.score} / ${data.total} 問（自動採点・講師判定の対象のみ）`));
  }

  data.questions.forEach((q, i) => {
    const box = el("div", {class: "q"});
    box.append(el("div", {class: "prompt"}, el("span", {class: "num", text: `Q${i + 1}`}), q.prompt));
    const name = `q_${data.id}_${q.id}`;
    const v = values[q.id];
    if (q.type === "single" || q.type === "multi") {
      const multi = q.type === "multi";
      if (multi) box.append(el("div", {class: "legend", text: "当てはまるものをすべて選んでください"}));
      for (const o of q.options) {
        const checked = multi ? Array.isArray(v) && v.includes(o.key) : v === o.key;
        const inp = el("input", {type: multi ? "checkbox" : "radio", name, value: o.key, checked, disabled,
          onchange: () => {
            if (multi) {
              const cur = new Set(values[q.id] || []);
              inp.checked ? cur.add(o.key) : cur.delete(o.key);
              values[q.id] = q.options.map(x => x.key).filter(k => cur.has(k));
            } else values[q.id] = o.key;
            changed();
          }});
        box.append(el("label", {class: "opt"}, inp, el("span", {}, o.key !== o.label ? el("b", {text: o.key + "　"}) : null, o.label)));
      }
    } else if (q.type === "grid") {
      const labeled = q.columns.some(c => c.key !== c.label);
      if (labeled) box.append(el("div", {class: "legend"}, q.columns.map(c => `${c.key}：${c.label}`).join("　／　")));
      const t = el("table", {class: "grid"});
      t.append(el("tr", {}, el("th", {}), q.columns.map(c => el("th", {text: c.key}))));
      for (const r of q.rows) {
        const tr = el("tr", {}, el("th", {class: "r", text: r}));
        for (const c of q.columns) {
          const inp = el("input", {type: "radio", name: `${name}_${r}`, value: c.key, disabled,
            "aria-label": `${r}：${c.label}`, checked: v && v[r] === c.key,
            onchange: () => { values[q.id] = Object.assign({}, values[q.id], {[r]: c.key}); changed(); }});
          tr.append(el("td", {}, inp));
        }
        t.append(tr);
      }
      box.append(t);
    } else if (q.type === "grid_text") {
      const t = el("table", {class: "grid"});
      t.append(el("tr", {}, el("th", {}), q.columns.map(c => el("th", {text: c.label}))));
      for (const r of q.rows) {
        const tr = el("tr", {}, el("th", {class: "r", text: r}));
        for (const c of q.columns) {
          const cur = (v && v[r] && v[r][c.key]) || "";
          const inp = el("input", {type: "text", value: cur, disabled, "aria-label": `${r}：${c.label}`,
            oninput: () => {
              const all = Object.assign({}, values[q.id]);
              all[r] = Object.assign({}, all[r], {[c.key]: inp.value});
              values[q.id] = all; changed();
            }});
          tr.append(el("td", {}, inp));
        }
        t.append(tr);
      }
      box.append(el("div", {class: "grid-x"}, t));  // 列が多い表は、狭い画面では表の中だけ横に動かす
    } else if (q.type === "fields") {
      // 見出し付きの欄を並べる。値は {欄の id: 文字列}
      const cur = v && typeof v === "object" && !Array.isArray(v) ? v : {};
      const marks = (data.feedback && data.feedback[q.id] && data.feedback[q.id].fields) || {};
      const list = el("div", {class: "flds"});
      for (const f of q.fields) {
        const fid = `${name}_${f.id}`, hid = f.input_hint ? `${fid}_hint` : null, m = marks[f.id];
        const inp = el(f.multiline ? "textarea" : "input", {type: f.multiline ? null : "text", class: f.multiline ? "short-ml" : "full", id: fid, disabled,
          placeholder: f.placeholder || "", autocomplete: "off", spellcheck: "false", "aria-describedby": hid,
          oninput: () => {
            const old = values[q.id];
            values[q.id] = Object.assign({}, old && typeof old === "object" ? old : {}, {[f.id]: inp.value}); changed();
          }});
        inp.value = cur[f.id] || "";
        list.append(el("div", {class: "fld"}, el("label", {for: fid, text: f.label}),
          el("div", {class: "fld-in"}, inp, hid ? el("div", {class: "input-hint", id: hid, text: f.input_hint}) : null),
          m === true ? el("span", {class: "fm ok", text: "○", "aria-label": "正解"})
            : m === undefined ? null : (t => el("span", {class: "fm na", text: "－", title: t, "aria-label": t}))(
              m === null ? "自動採点の対象外" : "自動判定では一致しませんでした")));
      }
      box.append(list);
    } else if (q.type === "short" && q.multiline) {
      const ta = el("textarea", {class: "short-ml", disabled, placeholder: q.placeholder || (q.input_hint ? "" : "1行に1つずつ入力"), rows: 3,
        spellcheck: "false", oninput: () => { values[q.id] = ta.value; changed(); }});
      ta.value = v || "";
      box.append(ta);
    } else if (q.type === "short") {
      const inp = el("input", {type: "text", class: "full", value: v || "", disabled, placeholder: q.placeholder || "",
        autocomplete: "off", spellcheck: "false", oninput: () => { values[q.id] = inp.value; changed(); }});
      box.append(inp);
    } else {
      const ta = el("textarea", {disabled, placeholder: q.placeholder || "", rows: 4,
        oninput: () => { values[q.id] = ta.value; changed(); }});
      ta.value = v || "";
      box.append(ta);
    }
    if (q.input_hint) {
      const hid = `${name}_hint`;
      box.append(el("div", {class: "input-hint", id: hid, text: q.input_hint}));
      box.querySelectorAll("input,textarea").forEach(x => x.hasAttribute("aria-describedby") || x.setAttribute("aria-describedby", hid));
    }
    const fb = data.feedback && data.feedback[q.id];
    // 自動採点しない設問は、不正解と見間違えないように「対象外」と書く（要採点なら「講師の採点待ち」）
    // 入力した文字が一致しないだけのものは「不正解」と言い切らない（打ち間違い・書き方の違いかもしれない）
    const see = fb && fb.answer_text ? "（答えと見比べてください）" : "";
    const miss = fb && q.fields && fb.fields ? q.fields.filter(f => fb.fields[f.id] === false).map(f => f.label) : [];
    const nograde = fb && fb.soft === "unanswered" ? "未回答です"
      : fb && fb.soft === "unmatched" ? (miss.length ? `自動判定では一致しない欄があります：${miss.join("、")}${see}` : `自動判定では一致しませんでした${see}`)
      : fb && fb.correct === null && !q.graded
      ? (fb.pending ? "講師の採点待ちです" : `自動採点の対象外です${see}`) : "";
    if (fb && (fb.correct !== null || nograde || fb.answer_text || fb.explanation)) {
      const cls = fb.correct === true ? "fb ok" : fb.correct === false && !fb.soft ? "fb ng" : "fb";
      box.append(el("div", {class: cls},
        nograde ? el("div", {class: "nograde", text: nograde}) : null,
        fb.correct === null || fb.soft ? null : el("div", {class: "mark", text: fb.correct ? "○ 正解" : "× 不正解"}),
        fb.answer_text ? el("div", {class: "fb-sec"}, el("div", {class: "fb-l", text: "答え"}), fbTable(q, fb.answer_text) || fbText(fb.answer_text)) : null,
        fb.explanation ? el("div", {class: "fb-sec"}, el("div", {class: "fb-l", text: "解説"}), fbText(fb.explanation)) : null));
    }
    root.append(box);
  });
  return values;
}

// 答え・解説の文：「・」で始まる行は箇条書き、ほかの行は段落にする
function fbText(text) {
  const out = el("div", {class: "fb-body"});
  let ul = null;
  for (const line of String(text).split("\n")) {
    if (!line.trim()) { ul = null; continue; }
    const m = line.match(/^\s*[・•\-]\s*(.*)$/);
    if (m) { if (!ul) out.append(ul = el("ul")); ul.append(el("li", {text: m[1]})); }
    else { ul = null; out.append(el("p", {text: line})); }
  }
  return out;
}

// 表（記述）の解答例が「行：値／値／値」の形なら、設問と同じ表にする
function fbTable(q, text) {
  if (q.type !== "grid_text" || !q.rows || !q.columns) return null;
  const lines = String(text).split("\n").filter(x => x.trim());
  const rows = [];
  for (const line of lines) {
    const r = q.rows.find(x => line.startsWith(x + "：") || line.startsWith(x + ":"));
    if (!r) return null;
    const cells = line.slice(r.length + 1).split("／").map(x => x.trim());
    if (cells.length !== q.columns.length) return null;
    rows.push([r, cells]);
  }
  if (!rows.length) return null;
  return el("div", {class: "fb-tbl"}, el("table", {},
    el("tr", {}, el("th", {}), q.columns.map(c => el("th", {text: c.label}))),
    rows.map(([r, cells]) => el("tr", {}, el("th", {class: "r", text: r}), cells.map(c => el("td", {text: c}))))));
}

async function api(method, url, body) {
  const r = await fetch(url, {method, headers: {"Content-Type": "application/json", "X-Requested-With": "fetch"},
    body: body === undefined ? undefined : JSON.stringify(body), credentials: "same-origin"});
  if (r.status === 401) { location.href = location.pathname.startsWith("/admin") ? "/admin/login" : "/"; throw new Error("401"); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || `エラー（${r.status}）`);
  return j;
}
