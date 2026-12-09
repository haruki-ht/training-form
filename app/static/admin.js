// 管理画面：進捗ボードと演習の詳細（集計・公開操作）。
"use strict";

// 「チャレンジ1-1：whois コマンド」→ 1段目「チャレンジ1-1」、2段目「whois コマンド」
// 前半が種類名そのもの（「ミニ演習：〇〇」）なら、上の段と重なるので後半だけを表示する
function splitTitle(t, kindLabel) {
  const m = t.match(/^(.+?)[：:]\s*(.*)$/);
  if (m && m[1] === kindLabel) return [el("b", {class: "clamp", text: m[2]})];
  return m ? [el("b", {text: m[1]}), el("span", {text: m[2]})] : [el("b", {text: t}), el("span", {})];
}

function initBoard(eventId, course, kind) {
  const $ = s => document.querySelector(s);
  const S = {course, kind: kind || "", data: null};
  const KINDS = {};

  document.querySelectorAll("#course-tabs button").forEach(b => b.addEventListener("click", () => {
    S.course = b.dataset.course; S.kind = "";
    document.querySelectorAll("#course-tabs button").forEach(x => x.classList.toggle("on", x === b));
    load();
  }));
  document.querySelectorAll("[data-bulk]").forEach(b => b.addEventListener("click", async () => {
    const label = `${b.textContent}（${S.kind ? KINDS[S.kind] : "すべての種類"}）`;
    if (!confirm(`${label} を実行します。よろしいですか？`)) return;
    await api("POST", `/api/a/events/${eventId}/bulk`, {course: S.course, kind: S.kind, field: b.dataset.bulk, value: b.dataset.value === "1"});
    load();
  }));

  async function load() {
    if (!S.course) return;
    let d;
    try { d = await api("GET", `/api/a/events/${eventId}/board?course=${encodeURIComponent(S.course)}`); }
    catch (e) { $("#board-updated").textContent = "更新できませんでした：" + e.message; return; }
    S.data = d;
    draw();
    $("#board-updated").textContent = "更新 " + new Date().toLocaleTimeString("ja-JP");
    history.replaceState(null, "", `?course=${encodeURIComponent(S.course)}&kind=${encodeURIComponent(S.kind)}`);
  }

  function draw() {
    const d = S.data;
    const kinds = [];
    for (const k of d.kinds) if (d.columns.some(c => c.kind === k.id)) kinds.push(k);
    kinds.forEach(k => KINDS[k.id] = k.label);
    const kt = $("#kind-tabs");
    kt.replaceChildren(el("button", {class: S.kind ? "" : "on", text: "すべて", onclick: () => { S.kind = ""; draw(); }}),
      ...kinds.map(k => el("button", {class: S.kind === k.id ? "on" : "", text: k.label, onclick: () => { S.kind = k.id; draw(); }})));
    // 種類ごとにまとめる（上の段＝種類、下の段＝演習）。種類が2つ以上なら種類ごとの小計列を付ける
    const groups = kinds.filter(k => !S.kind || k.id === S.kind)
      .map(k => ({...k, cols: d.columns.filter(c => c.kind === k.id)})).filter(g => g.cols.length);
    const cols = groups.flatMap(g => g.cols);
    const sub = groups.length > 1;
    const t = $("#board");
    const g1 = el("tr", {class: "grp"}, el("th", {class: "u", rowspan: 2}, `受講者 ${d.participants} 人`));
    const g2 = el("tr", {class: "cols"});
    for (const g of groups) {
      g1.append(el("th", {class: "gs grp-h", colspan: g.cols.length + (sub ? 1 : 0)}, g.label, el("span", {class: "muted small", text: `（${g.cols.length}）`})));
      g.cols.forEach((c, i) => {
        const st = c.state;
        const flags = [!st.visible ? "非表示" : "", !st.accepting ? "締切" : "", st.revealed ? "解答公開" : ""].filter(Boolean).join("・");
        g2.append(el("th", {title: c.title, class: i === 0 ? "gs" : ""},
          el("a", {class: "colhead", href: `/admin/events/${eventId}/ex/${encodeURIComponent(S.course)}/${encodeURIComponent(c.id)}`},
            ...splitTitle(c.title, g.label)),
          el("div", {class: "rate", text: `${c.rate}%`}),
          el("div", {class: "bar"}, el("i", {style: `width:${c.rate}%`})),
          flags ? el("div", {class: "small", style: "color:#a35a00", text: flags}) : null));
      });
      if (sub) g2.append(el("th", {class: "subt", text: "小計"}));
    }
    g1.append(el("th", {class: "gs", rowspan: 2, text: "提出数"}));
    const isDone = x => !["none", "draft"].includes(x.status);
    const rows = [g1, g2];
    for (const r of d.rows) {
      const tr = el("tr", {}, el("th", {class: "u"},
        el("a", {href: `/admin/events/${eventId}/participants/${r.id}`, text: r.user_id}),
        r.label ? el("span", {class: "muted", text: " " + r.label}) : null));
      for (const g of groups) {
        g.cols.forEach((c, i) => {
          const x = r.cells[c.id];
          const txt = x.status === "none" ? "" : x.status === "draft" ? `${x.answered}/${x.questions}問` :
            x.total ? `${x.score}/${x.total}` : "済";
          tr.append(el("td", {class: `c s-${x.status}${i === 0 ? " gs" : ""}`, title: `${r.user_id}：${c.title}\n${x.label}（回答 ${x.answered}/${x.questions} 問）${x.resubmitted ? "\n再提出あり" : ""}`,
            text: txt + (x.resubmitted ? "*" : "")}));
        });
        if (sub) tr.append(el("td", {class: "subt", text: `${g.cols.filter(c => isDone(r.cells[c.id])).length}/${g.cols.length}`}));
      }
      tr.append(el("td", {class: "gs", text: `${cols.filter(c => isDone(r.cells[c.id])).length}/${cols.length}`}));
      rows.push(tr);
    }
    if (!d.rows.length) rows.push(el("tr", {}, el("td", {colspan: cols.length + groups.length * (sub ? 1 : 0) + 2, class: "muted", text: "受講者IDが登録されていません（下の「受講者ID」から登録）"})));
    t.replaceChildren(el("thead", {}, rows[0], rows[1]), el("tbody", {}, ...rows.slice(2)));
  }

  load();
  setInterval(load, 5000);
}

function initExercise(eventId, course, exId, minutes, screen) {
  const $ = s => document.querySelector(s);
  const base = `/api/a/events/${eventId}/ex/${encodeURIComponent(course)}/${encodeURIComponent(exId)}`;
  let state = null;

  async function setState(body) {
    state = await api("POST", base + "/state", body);
    drawState();
    load();
  }

  function drawState() {
    if (!state || screen) return;
    document.querySelectorAll("#ctrl .toggle").forEach(t => t.classList.toggle("on", !!state[t.dataset.k]));
    document.querySelectorAll("#hints .toggle").forEach(t => t.classList.toggle("on", state.hints.includes(+t.dataset.hint)));
  }

  if (!screen) {
    document.querySelectorAll("#ctrl .toggle").forEach(t => t.addEventListener("click", () => {
      const k = t.dataset.k, v = !state[k];
      if (k === "revealed" && v && !confirm("解答・解説を受講者に公開します（回答の変更はできなくなります）。よろしいですか？")) return;
      setState({[k]: v});
    }));
    document.querySelectorAll("#hints .toggle").forEach(t => t.addEventListener("click", () => {
      const i = +t.dataset.hint, cur = new Set(state.hints);
      cur.has(i) ? cur.delete(i) : cur.add(i);
      setState({hints: [...cur]});
    }));
    $("#timer-start").addEventListener("click", () => setState({timer: "start"}));
    $("#timer-reset").addEventListener("click", () => setState({timer: "reset"}));
  }

  function tick() {
    const t = $("#timer");
    if (!state || !state.started_at) { t.textContent = "--:--"; t.classList.remove("over"); return; }
    const s = Math.max(0, Math.floor((Date.now() - new Date(state.started_at).getTime()) / 1000));
    t.textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
    t.classList.toggle("over", minutes > 0 && s > minutes * 60);
  }

  function distRows(items, n, showAns) {
    const max = Math.max(1, n);
    return el("div", {class: "dist"}, items.map(it => el("div", {class: "row" + (showAns && it.is_answer ? " ans" : "")},
      el("div", {class: "lab", text: it.label + (showAns && it.is_answer ? "（正解）" : "")}),
      el("div", {class: "track"}, el("i", {style: `width:${Math.round(100 * it.count / max)}%`})),
      el("div", {text: `${it.count}`}))));
  }

  async function manual(pid, qid, v) {
    await api("POST", `/api/a/events/${eventId}/manual`, {participant_id: pid, course, exercise_id: exId, question_id: qid, value: v});
    load();
  }

  const openDetails = new Set();
  async function load() {
    let d;
    try { d = await api("GET", base); } catch (e) { return; }
    state = d.state; drawState(); tick();
    $("#k-sub").textContent = d.submitted; $("#k-n").textContent = d.participants;
    if ($("#k-draft")) $("#k-draft").textContent = d.drafts;
    document.querySelectorAll("details.texts").forEach(x => x.open ? openDetails.add(x.dataset.q) : openDetails.delete(x.dataset.q));
    const showAns = !screen || state.revealed;  // 投影画面では公開前に正解を映さない
    const out = [];
    d.questions.forEach((q, i) => {
      const box = el("div", {class: "card"});
      box.append(el("h3", {style: "margin-top:0"}, `Q${i + 1}　${q.prompt}`));
      const rate = q.graded && showAns ? `正答率 ${Math.round(100 * q.correct / q.graded)}%（${q.correct}/${q.graded}）` : "";
      box.append(el("div", {class: "muted", text: `回答 ${q.answered} 人　${rate}`}));
      if (q.dist) box.append(distRows(q.dist.map(o => ({...o, label: o.key === o.label ? o.key : `${o.key}：${o.label}`})), d.participants, showAns));
      if (q.grid) {
        const t = el("table", {class: "grid"}, el("tr", {}, el("th", {}), q.columns.map(c => el("th", {text: c.key}))));
        for (const r of q.grid) t.append(el("tr", {}, el("th", {class: "r", text: r.row}),
          r.cells.map(c => el("td", {style: showAns && c.is_answer ? "background:#bfe8cf;font-weight:bold" : "", text: c.count || ""}))));
        box.append(t);
      }
      if (!screen && q.wrong_top && q.wrong_top.length) box.append(el("div", {class: "small"}, el("b", {text: "よくある誤答："}),
        q.wrong_top.map(w => `${w.text}（${w.count}）`).join("、")));
      else if (q.top && q.top.length && !q.gradable && !screen) box.append(el("div", {class: "small"}, el("b", {text: "多い回答："}),
        q.top.map(w => `${w.text}（${w.count}）`).join("、")));
      if (showAns && (q.answer_text || q.explanation)) box.append(el("div", {class: "fb"},
        q.answer_text ? el("div", {}, el("b", {text: "答え："}), q.answer_text) : null,
        q.explanation ? el("div", {}, el("b", {text: "解説："}), q.explanation) : null));
      if (!screen && q.texts) {
        const det = el("details", {class: "texts", "data-q": q.id}, el("summary", {text: `回答を表示（${q.texts.length} 件）`}));
        det.open = openDetails.has(q.id);
        for (const t of q.texts) det.append(el("div", {class: "t"},
          el("a", {href: `/admin/events/${eventId}/participants/${t.participant_id}`, text: t.user_id}),
          el("div", {text: t.text}),
          el("span", {class: "ctrl"},
            el("button", {class: "sm " + (t.manual === 1 ? "" : "sub"), text: "○", title: "正解にする", onclick: () => manual(t.participant_id, q.id, t.manual === 1 ? null : 1)}),
            el("button", {class: "sm " + (t.manual === 0 ? "danger" : "sub"), text: "×", title: "不正解にする", onclick: () => manual(t.participant_id, q.id, t.manual === 0 ? null : 0)}))));
        box.append(det);
      }
      out.push(box);
    });
    $("#stats").replaceChildren(...out);
  }

  load();
  setInterval(load, 5000);
  setInterval(tick, 1000);
}
