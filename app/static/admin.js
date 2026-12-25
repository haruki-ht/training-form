// 管理画面：進捗ボードと演習の詳細（集計・公開操作）。
"use strict";

// 「チャレンジ1-1：whois コマンド」→ 1段目「チャレンジ1-1」、2段目「whois コマンド」
// 前半が種類名そのもの（「ミニ演習：〇〇」）なら、上の段と重なるので後半だけを表示する
function splitTitle(t, kindLabel) {
  const m = t.match(/^(.+?)[：:]\s*(.*)$/);
  if (m && m[1] === kindLabel) return [el("b", {class: "clamp", text: m[2]})];
  return m ? [el("b", {text: m[1]}), el("span", {text: m[2]})] : [el("b", {text: t}), el("span", {})];
}

// 細い列の見出し：番号（「チャレンジ1-1」の「1-1」）と、縦書きにする短い名前（「VirusTotal（ハッシュ値）」の「VirusTotal」）
function shortTitle(t, kindLabel) {
  const m = t.match(/^(.+?)[：:]\s*(.*)$/);
  let head = m ? m[1] : "", rest = m ? m[2] : t;
  if (head.startsWith(kindLabel)) head = head.slice(kindLabel.length);
  return {num: head.trim(), tool: rest.replace(/[（(][^（(]*$/, "").trim() || rest};
}

function initBoard(eventId, course, kind) {
  const $ = s => document.querySelector(s);
  const S = {course, kind: kind || "", data: null, prev: null, flash: new Map()};
  // 列の幅：auto（横に収まらないときだけ細く）／wide（詳しく）／dense（細く）。ブラウザに覚えておく
  const DKEY = "tf:board:cols";
  let colMode = localStorage.getItem(DKEY) || "auto";
  document.querySelectorAll("#col-tabs button").forEach(b => {
    b.classList.toggle("on", b.dataset.mode === colMode);
    b.addEventListener("click", () => {
      colMode = b.dataset.mode; localStorage.setItem(DKEY, colMode);
      document.querySelectorAll("#col-tabs button").forEach(x => x.classList.toggle("on", x === b));
      draw();
    });
  });
  const KINDS = {};
  const baseTitle = document.title;
  const isDone = x => !["none", "draft"].includes(x.status);

  document.querySelectorAll("#course-tabs button").forEach(b => b.addEventListener("click", () => {
    S.course = b.dataset.course; S.kind = ""; S.prev = null;
    document.querySelectorAll("#course-tabs button").forEach(x => x.classList.toggle("on", x === b));
    load();
  }));
  document.querySelectorAll("[data-bulk]").forEach(b => b.addEventListener("click", async () => {
    b.closest("details")?.removeAttribute("open");
    const label = `${b.textContent}（${S.kind ? KINDS[S.kind] : "すべての種類"}）`;
    if (!confirm(`${label} を実行します。よろしいですか？`)) return;
    await api("POST", `/api/a/events/${eventId}/bulk`, {course: S.course, kind: S.kind, field: b.dataset.bulk, value: b.dataset.value === "1"});
    load();
  }));

  async function load() {
    if (!S.course) return;
    let d;
    try { d = await api("GET", `/api/a/events/${eventId}/board?course=${encodeURIComponent(S.course)}`); }
    catch (e) { $("#board-updated").textContent = "更新できませんでした：" + e.message; $("#board-updated").classList.add("err"); return; }
    // 前回から新しく提出（再提出を含む）されたセルを数秒光らせる
    const cur = new Map(), t0 = Date.now();
    for (const r of d.rows) for (const [id, x] of Object.entries(r.cells)) {
      const k = `${r.id}/${id}`, v = isDone(x) ? x.submitted_at || "done" : "";
      cur.set(k, v);
      if (S.prev && v && S.prev.get(k) !== v) S.flash.set(k, t0);
    }
    S.prev = cur;
    for (const [k, at] of S.flash) if (t0 - at > 6000) S.flash.delete(k);
    S.data = d;
    draw();
    // 採点待ちがあれば、最初の採点待ちの演習へ一度で移動できるようにする
    const pe = $("#board-pending"), pc = d.columns.find(c => c.pending);
    pe.hidden = !d.pending;
    pe.textContent = `採点待ち ${d.pending} 件を採点`;
    if (pc) pe.href = `/admin/events/${eventId}/ex/${encodeURIComponent(S.course)}/${encodeURIComponent(pc.id)}#pending`;
    const lede = $("#board-lede");
    if (lede) {
      const cells = d.rows.length * d.columns.length;
      const done = d.rows.reduce((n, r) => n + d.columns.filter(c => isDone(r.cells[c.id])).length, 0);
      lede.replaceChildren(`${d.course_title || ""}${d.course_title ? "・" : ""}受講者 ${d.participants} 人・提出 `,
        el("b", {text: `${done}`}), ` / ${cells}`,
        d.pending ? el("span", {}, "・採点待ち ", el("b", {text: `${d.pending} 件`})) : "・採点待ちなし");
    }
    $("#board-updated").classList.remove("err");
    document.title = (d.pending ? `(${d.pending}) ` : "") + baseTitle;
    $("#board-updated").textContent = new Date().toLocaleTimeString("ja-JP") + " に更新";
    history.replaceState(null, "", `?course=${encodeURIComponent(S.course)}&kind=${encodeURIComponent(S.kind)}${location.hash}`);
  }

  function draw() {
    if (!S.data) return;
    if (colMode !== "auto") return drawTable(colMode === "dense");
    drawTable(false);
    const w = document.querySelector(".board-wrap");
    if (w.scrollWidth > w.clientWidth + 2) drawTable(true);
  }

  function drawTable(dense) {
    const d = S.data;
    const kinds = [];
    for (const k of d.kinds) if (d.columns.some(c => c.kind === k.id)) kinds.push(k);
    kinds.forEach(k => KINDS[k.id] = k.label);
    const kt = $("#kind-tabs");
    kt.replaceChildren(el("button", {class: S.kind ? "" : "on", text: "すべて", onclick: () => { S.kind = ""; draw(); }}),
      ...kinds.map(k => el("button", {class: S.kind === k.id ? "on" : "", onclick: () => { S.kind = k.id; draw(); }},
        k.label, el("span", {class: "count", text: String(d.columns.filter(c => c.kind === k.id).length)}))));
    // 種類ごとにまとめる（上の段＝種類、下の段＝演習）。種類が2つ以上なら種類ごとの小計列を付ける
    const groups = kinds.filter(k => !S.kind || k.id === S.kind)
      .map(k => ({...k, cols: d.columns.filter(c => c.kind === k.id)})).filter(g => g.cols.length);
    const cols = groups.flatMap(g => g.cols);
    const sub = groups.length > 1;
    const t = $("#board");
    const g1 = el("tr", {class: "grp"}, el("th", {class: "u", rowspan: dense ? 3 : 2}, `受講者 ${d.participants} 人`));
    const g2 = el("tr", {class: "cols"});
    const gT = el("tr", {class: "tools"});  // 細い列：同じツールが続く列をまとめ、名前を斜めに1回だけ出す
    for (const g of groups) {
      g1.append(el("th", {class: "gs grp-h", colspan: g.cols.length + (sub ? 1 : 0)}, g.label, el("span", {class: "muted", text: `${g.cols.length} 演習`})));
      const shorts = g.cols.map((c, i) => {
        const s = shortTitle(c.title, g.label);
        if (!s.num) s.num = String(i + 1);
        return s;
      });
      shorts.forEach((s, i) => {  // 番号が重なる列（Triage（1）・（2）など）は -1・-2 を付ける
        const same = shorts.filter(x => x.num === s.num);
        if (same.length > 1) s.label = `${s.num}-${same.indexOf(s) + 1}`;
      });
      if (dense) {
        for (let i = 0; i < g.cols.length;) {
          let j = i + 1;
          while (j < g.cols.length && shorts[j].tool === shorts[i].tool) j++;
          // 斜めの名前は右隣の見出しにはみ出すので、左の見出しほど上に重ねる
          gT.append(el("th", {class: `tl${i === 0 ? " gs" : ""}`, colspan: j - i, style: `z-index:${400 - gT.children.length}`,
            title: g.cols.slice(i, j).map(c => c.title).join("\n")},
            el("span", {class: "dg", text: shorts[i].tool})));
          i = j;
        }
        if (sub) gT.append(el("th", {class: "subt"}));
      }
      g.cols.forEach((c, i) => {
        const st = c.state;
        const flags = [!st.visible ? "非表示" : "", !st.accepting ? "締切" : "", st.revealed ? "解答公開" : ""].filter(Boolean).join("・");
        const href = `/admin/events/${eventId}/ex/${encodeURIComponent(S.course)}/${encodeURIComponent(c.id)}`;
        if (dense) {
          const s = shorts[i];
          const marks = [!st.visible ? "非" : "", !st.accepting ? "締" : "", st.revealed ? "公" : ""].join("");
          g2.append(el("th", {class: `dn${i === 0 ? " gs" : ""}${st.visible ? "" : " off"}`,
            title: `${c.title}\n提出 ${c.rate}%${c.pending ? `・採点待ち ${c.pending} 人` : ""}${flags ? `\n${flags}` : ""}`},
            el("a", {class: "colhead", href}, el("b", {text: s.label || s.num})),
            el("div", {class: "bar"}, el("i", {style: `width:${c.rate}%`})),
            el("div", {class: "dn-foot"},
              c.pending ? el("span", {class: "pend-dot", text: String(c.pending)}) : null,
              marks ? el("span", {class: "mk", text: marks}) : null)));
          return;
        }
        g2.append(el("th", {title: c.title, class: i === 0 ? "gs" : ""},
          el("a", {class: "colhead", href}, ...splitTitle(c.title, g.label)),
          el("div", {class: "rate", title: "提出した受講者の割合"}, `${c.rate}%`),
          el("div", {class: "bar"}, el("i", {style: `width:${c.rate}%`})),
          c.pending ? el("div", {class: "pend-col", text: `採点待ち ${c.pending} 人`}) : null,
          flags ? el("div", {class: "flags", text: flags}) : null));
      });
      if (sub) g2.append(el("th", {class: "subt", text: "小計"}));
    }
    g1.append(el("th", {class: "gs tot", rowspan: dense ? 3 : 2, text: "提出数"}));
    const head = dense ? [g1, gT, g2] : [g1, g2];
    const rows = [];
    for (const r of d.rows) {
      const tr = el("tr", {}, el("th", {class: "u"},
        el("a", {href: `/admin/events/${eventId}/participants/${r.id}`, text: r.user_id}),
        r.label ? el("span", {class: "muted", text: " " + r.label}) : null));
      for (const g of groups) {
        g.cols.forEach((c, i) => {
          const x = r.cells[c.id];
          const txt = x.status === "none" ? "" : x.status === "draft" ? `${x.answered}/${x.questions}${dense ? "" : "問"}` :
            x.status === "pending" ? (dense ? `${x.pending}` : `未採点 ${x.pending}`) : x.total ? `${x.score}/${x.total}` : "提出";
          const k = `${r.id}/${c.id}`, fl = S.flash.get(k);
          const td = el("td", {class: `c s-${x.status}${i === 0 ? " gs" : ""}${fl ? " flash" : ""}`,
            title: `${r.user_id}：${c.title}\n${x.label}（回答 ${x.answered}/${x.questions} 問）${x.pending ? `\n未採点 ${x.pending} 件（クリックで採点画面へ）` : ""}${x.resubmitted ? "\n再提出あり" : ""}`,
            text: txt + (x.resubmitted ? "*" : "")});
          if (x.unchecked && x.status !== "pending") {
            td.append(el("span", {class: "unchk", role: "img", "aria-label": "未確認の記述あり"}));
            td.title += `\n未確認の記述 ${x.unchecked} 件（要採点ではない設問。クリックで演習の詳細へ）`;
          }
          if (fl) td.style.animationDelay = `-${Date.now() - fl}ms`;  // 再描画しても光り始めに戻さない
          if (x.status === "pending" || x.unchecked) {
            td.classList.add("go");
            td.onclick = () => location.href = `/admin/events/${eventId}/ex/${encodeURIComponent(S.course)}/${encodeURIComponent(c.id)}#pending`;
          }
          tr.append(td);
        });
        if (sub) tr.append(el("td", {class: "subt", text: `${g.cols.filter(c => isDone(r.cells[c.id])).length}/${g.cols.length}`}));
      }
      tr.append(el("td", {class: "gs tot", text: `${cols.filter(c => isDone(r.cells[c.id])).length}/${cols.length}`}));
      rows.push(tr);
    }
    if (!d.rows.length) rows.push(el("tr", {}, el("td", {colspan: cols.length + groups.length * (sub ? 1 : 0) + 2, class: "empty", text: "受講者IDが登録されていません。「受講者ID」タブから登録してください。"})));
    t.classList.toggle("dense", dense);
    t.replaceChildren(el("thead", {}, ...head), el("tbody", {}, ...rows));
  }

  // ボードの下の3つの欄（採点キュー・手が止まっている受講者・最近の動き）。全講座が対象
  const ago = m => m === null || m === undefined ? "—" : m < 1 ? "たった今" : m < 60 ? `${m} 分前` : `${Math.floor(m / 60)} 時間 ${m % 60} 分前`;
  const hm = t => t ? new Date(t).toLocaleTimeString("ja-JP", {hour: "2-digit", minute: "2-digit"}) : "—";
  const who = x => [el("b", {text: x.user_id}), x.label ? el("span", {class: "muted", text: ` ${x.label}`}) : null];
  const pHref = x => `/admin/events/${eventId}/participants/${x.participant_id}`;
  function fill(ol, items, row, empty, total) {
    ol.replaceChildren(...(items.length ? items.map(x => el("li", {}, row(x))) : [el("li", {class: "empty", text: empty})]));
    if (total > items.length) ol.append(el("li", {class: "more", text: `ほか ${total - items.length} 件`}));
  }
  async function loadActivity() {
    let d;
    try { d = await api("GET", `/api/a/events/${eventId}/activity`); } catch (e) { return; }
    const multi = new Set([...d.queue, ...d.feed].map(x => x.course)).size > 1;
    const exName = x => multi ? `${x.title}（${x.course_title}）` : x.title;
    $("#q-total").replaceChildren(el("b", {text: String(d.queue_total)}), " 件");
    fill($("#act-queue"), d.queue, x => el("a", {href: `/admin/events/${eventId}/ex/${encodeURIComponent(x.course)}/${encodeURIComponent(x.exercise_id)}?p=${x.participant_id}#q-${encodeURIComponent(x.question_id)}`,
      title: `${x.user_id}：${x.title} Q${x.qno}\n${x.prompt}`},
      el("span", {class: "l1"}, ...who(x), ` ・ ${exName(x)} Q${x.qno}`),
      el("span", {class: "t", text: ago(x.minutes)}),
      el("span", {class: "l2", text: x.prompt})), "採点待ちはありません。", d.queue_total);
    $("#s-total").replaceChildren(el("b", {text: String(d.stuck_total)}), " 人");
    $("#s-sub").textContent = `入力中のまま ${d.idle_min} 分以上保存がない人、${d.away_min} 分以上画面を開いていない人。`;
    const R = {idle: ["idle", "入力が止まっている"], away: ["", "画面を閉じている"], never: ["", "未ログイン"]};
    fill($("#act-stuck"), d.stuck, x => el("a", {href: pHref(x)},
      el("span", {class: "l1"}, el("span", {class: "tag " + R[x.reason][0], text: R[x.reason][1]}), ...who(x)),
      el("span", {class: "t" + (x.reason === "idle" ? " warn" : ""), text: x.reason === "never" ? "—" : x.reason === "idle" ? `${x.minutes} 分` : ago(x.minutes)}),
      el("span", {class: "l2", text: x.reason === "never" ? "まだログインしていません" :
        x.reason === "idle" ? `${exName(x.draft)} を入力中・最後の保存 ${hm(x.draft.updated_at)}` :
        `最後のアクセス ${ago(x.minutes)}${x.draft ? `・${exName(x.draft)} を入力中` : ""}`})),
      "いま、手が止まっている受講者はいません。", d.stuck_total);
    const F = {submit: ["sub", "提出"], resubmit: ["re", "再提出"], reopen: ["", "修正中"]};
    fill($("#act-feed"), d.feed, x => el("a", {href: pHref(x)},
      el("span", {class: "l1"}, el("span", {class: "tag " + F[x.kind][0], text: x.kind === "resubmit" ? `再提出 ${x.count} 回目` : F[x.kind][1]}), ...who(x)),
      el("span", {class: "t", text: ago(x.minutes)}),
      el("span", {class: "l2", text: `${exName(x)}・${hm(x.at)}`})), "まだ提出はありません。", 0);
  }

  load(); loadActivity();
  setInterval(() => { load(); loadActivity(); }, 5000);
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
    document.querySelectorAll(".toggle[role=switch]").forEach(t => t.setAttribute("aria-checked", t.classList.contains("on")));
  }

  if (!screen) {
    document.querySelectorAll("#ctrl .toggle").forEach(t => t.addEventListener("click", () => {
      const k = t.dataset.k, v = !state[k];
      setState({[k]: v});
    }));
    document.querySelectorAll("#hints .toggle").forEach(t => t.addEventListener("click", () => {
      const i = +t.dataset.hint, cur = new Set(state.hints);
      cur.has(i) ? cur.delete(i) : cur.add(i);
      setState({hints: [...cur]});
    }));
    // スイッチはキーボード（Enter・スペース）でも切り替える
    document.querySelectorAll(".toggle[role=switch]").forEach(t => t.addEventListener("keydown", ev => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); t.click(); }
    }));
    $("#timer-start").addEventListener("click", () => setState({timer: "start"}));
    $("#timer-reset").addEventListener("click", () => setState({timer: "reset"}));
  }

  function tick() {
    const t = $("#timer");
    if (!state || !state.started_at) { t.textContent = "未開始"; t.classList.remove("over"); t.classList.add("idle"); return; }
    t.classList.remove("idle");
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
  async function setReview(qids, value) {
    await api("POST", "/api/a/review", {course, exercise_id: exId, question_ids: qids, value});
    load();
  }
  if (!screen) {
    $("#review-all").addEventListener("click", () => setReview(null, true));
    $("#review-none").addEventListener("click", () => setReview(null, false));
    $("#review-reset").addEventListener("click", () => setReview(null, null));
    $("#only-pending").addEventListener("change", () => load());
  }

  const openDetails = new Set(), autoOpened = new Set();
  let focus = null;
  let first = true;
  async function load() {
    let d;
    try { d = await api("GET", base); } catch (e) { return; }
    state = d.state; drawState(); tick();
    $("#k-sub").textContent = d.submitted; $("#k-n").textContent = d.participants;
    if ($("#k-draft")) $("#k-draft").textContent = d.drafts;
    const onlyPending = !screen && $("#only-pending").checked;
    if (!screen) {
      $("#review-card").hidden = !d.reviewable_count;
      $("#review-count").textContent = `要採点 ${d.review_count} 問／記述式 ${d.reviewable_count} 問`;
      $("#k-pend").textContent = d.review_count ? d.pending : "—";
      $("#kpi-pend-cap").textContent = d.review_count ? "要採点の記述に ○／× が未付与" : "要採点の設問はありません";
    }
    document.querySelectorAll("details.texts").forEach(x => x.open ? openDetails.add(x.dataset.q) : openDetails.delete(x.dataset.q));
    // 進捗ボードの「採点待ち」・青い点のセルから来たときは、最初の未採点（なければ未確認）の設問の回答を開いて移動する
    const target = !first ? null : location.hash === "#pending" ? (d.questions.find(x => x.pending) || d.questions.find(x => x.unchecked))
      : d.questions.find(x => location.hash === `#q-${encodeURIComponent(x.id)}`) || null;
    const focusPid = first ? +(new URLSearchParams(location.search).get("p") || 0) : 0;
    if (target) openDetails.add(target.id);
    const showAns = !screen || state.revealed;  // 投影画面では公開前に正解を映さない
    const out = [];
    d.questions.forEach((q, i) => {
      const box = el("div", {class: "card qcard", id: `q-${q.id}`});
      box.append(el("h3", {}, el("span", {class: "qn", text: `Q${i + 1}`}), el("span", {class: "pt", text: q.prompt}),
        !screen && q.review ? el("span", {class: "badge " + (q.pending ? "b-pending" : "b-auto"), text: q.pending ? `未採点 ${q.pending}` : "要採点"}) : null));
      if (!screen && q.reviewable) box.append(el("div", {class: "review-ctl"},
        el("span", {class: "toggle" + (q.review ? " on" : ""), text: "要採点", title: "提出された回答に ○／× を付けるまで「採点待ち」として数える",
          onclick: () => setReview([q.id], !q.review)}),
        q.review_changed ? el("span", {class: "muted"}, `管理画面で変更済み（設問データでは${q.review_default ? "要採点" : "対象外"}）`,
          el("button", {class: "sm sub", style: "margin-left:.4rem", text: "既定に戻す", onclick: () => setReview([q.id], null)})) : null));
      box.append(el("div", {class: "qmeta"}, el("span", {}, "回答 ", el("b", {text: `${q.answered}`}), ` / ${d.participants} 人`),
        q.graded && showAns ? el("span", {}, "正答率 ", el("b", {text: `${Math.round(100 * q.correct / q.graded)}%`}), `（${q.correct} / ${q.graded}）`) : null));
      if (q.dist) box.append(distRows(q.dist.map(o => ({...o, label: o.key === o.label ? o.key : `${o.key}：${o.label}`})), d.participants, showAns));
      if (q.grid) {
        const t = el("table", {class: "grid"}, el("tr", {}, el("th", {}), q.columns.map(c => el("th", {text: c.key}))));
        for (const r of q.grid) t.append(el("tr", {}, el("th", {class: "r", text: r.row}),
          r.cells.map(c => el("td", {style: showAns && c.is_answer ? "background:var(--accent-soft);color:var(--accent-ink);font-weight:700" : "", text: c.count || ""}))));
        box.append(t);
      }
      if (!screen && q.wrong_top && q.wrong_top.length) box.append(el("div", {class: "wrongs"}, el("b", {text: "よくある誤答："}),
        q.wrong_top.map(w => `${w.text}（${w.count}）`).join("、")));
      else if (q.top && q.top.length && !q.gradable && !screen) box.append(el("div", {class: "wrongs"}, el("b", {text: "多い回答："}),
        q.top.map(w => `${w.text}（${w.count}）`).join("、")));
      if (!screen && q.fields && q.answered) for (const f of q.fields) box.append(el("div", {class: "wrongs"}, el("b", {text: f.label}),
        f.graded ? `　正答率 ${Math.round(100 * f.correct / f.graded)}%（${f.correct} / ${f.graded}）` : "",
        f.top.length ? `　${f.gradable ? "よくある誤答" : "多い回答"}：${f.top.map(w => `${w.text}（${w.count}）`).join("、")}` : ""));
      if (showAns && (q.answer_text || q.explanation)) box.append(el("div", {class: "fb"},
        q.answer_text ? el("div", {style: q.fields ? "white-space:pre-wrap" : null}, el("b", {text: "答え："}), q.answer_text) : null,
        q.explanation ? el("div", {}, el("b", {text: "解説："}), q.explanation) : null));
      if (!screen && q.texts) {
        const det = el("details", {class: "texts", "data-q": q.id},
          el("summary", {text: `回答を表示（${q.texts.length} 件${q.pending ? `・未採点 ${q.pending} 件` : ""}${q.unchecked ? `・未確認 ${q.unchecked} 件` : ""}）`}));
        // 未採点があれば最初の1回だけ自動で開く（あとは講師の開閉に従う）
        if (q.pending && !autoOpened.has(q.id)) { autoOpened.add(q.id); openDetails.add(q.id); }
        det.open = openDetails.has(q.id) || onlyPending;
        for (const t of q.texts) {
          const open = q.reviewable && t.submitted && t.manual === null, pend = open && q.review;
          if (onlyPending && !open) continue;
          det.append(el("div", {class: "t" + (pend ? " pend" : ""), "data-pid": t.participant_id},
          el("a", {href: `/admin/events/${eventId}/participants/${t.participant_id}`, text: t.user_id}),
          el("div", {text: t.text}),
          el("span", {class: "ctrl"}, pend ? el("b", {class: "pm", text: "未採点"}) : open ? el("span", {class: "pm small", text: "未確認"}) : !t.submitted ? el("span", {class: "muted small", text: "未提出"}) : null,
            // もう一度押しても取り消さない（取り消しは「取消」で明示的に）
            el("button", {class: "sm " + (t.manual === 1 ? "" : "sub"), text: "○", title: "正解にする", onclick: () => t.manual !== 1 && manual(t.participant_id, q.id, 1)}),
            el("button", {class: "sm " + (t.manual === 0 ? "danger" : "sub"), text: "×", title: "不正解にする", onclick: () => t.manual !== 0 && manual(t.participant_id, q.id, 0)}),
            t.manual !== null ? el("button", {class: "sm sub", text: "取消", title: "○／× を取り消す（自動採点・未確認に戻す）", onclick: () => manual(t.participant_id, q.id, null)}) : null)));
        }
        box.append(det);
      }
      out.push(box);
    });
    $("#stats").replaceChildren(...out);
    // 進捗ボードの「採点待ち」セルから来たときは、最初の未採点の設問まで移動する
    // 採点キューから来た回答は、5 秒ごとに描き直しても枠を付けたままにする（移動は最初の1回だけ）
    if (target && focusPid) focus = {q: target.id, pid: focusPid};
    const fr = focus ? document.querySelector(`#q-${CSS.escape(focus.q)} .texts .t[data-pid="${focus.pid}"]`) : null;
    if (fr) fr.classList.add("focus");
    if (fr && first) fr.scrollIntoView({block: "center"});
    else if (target) document.getElementById(`q-${target.id}`).scrollIntoView({block: "start"});
    first = false;
  }

  load();
  setInterval(load, 5000);
  setInterval(tick, 1000);
}

// 設問データの編集画面：フォームの内容を集めて YAML に書き戻す
function initEdit() {
  const f = document.getElementById("edit");
  const $ = s => document.querySelector(s);
  let dirty = false;
  f.addEventListener("input", () => { dirty = true; });
  window.addEventListener("beforeunload", ev => { if (dirty) { ev.preventDefault(); ev.returnValue = ""; } });
  $("#add-hint").addEventListener("click", () => {
    $("#hints").append(el("div", {class: "hint-edit", "data-hint": ""},
      el("input", {type: "text", name: "h-title", placeholder: "見出し"}), el("textarea", {name: "h-body", rows: 2}),
      el("label", {class: "chk"}, el("input", {type: "checkbox", name: "h-vol"}), " 講座前に確認")));
  });
  const v = (root, n) => { const x = root.querySelector(`[name="${n}"]`); return x ? (x.type === "checkbox" ? x.checked : x.value) : undefined; };

  function collect() {
    const d = {title: v(f, "title"), minutes: v(f, "minutes"), context: v(f, "context"), note: v(f, "note"), questions: {}};
    d.hints = [...f.querySelectorAll("[data-hint]")].map(h => ({title: v(h, "h-title"), body: v(h, "h-body"), volatile: v(h, "h-vol")}));
    for (const s of f.querySelectorAll(".q-edit")) {
      const q = {prompt: v(s, "prompt"), explanation: v(s, "explanation")}, t = s.dataset.type, id = s.dataset.q;
      for (const k of ["auto_grade", "review", "volatile", "placeholder", "input_hint", "multiline", "items"]) { const x = v(s, k); if (x !== undefined) q[k] = x; }
      if (t === "single") q.answer = (s.querySelector(`[name="ans-${id}"]:checked`) || {}).value || null;
      else if (t === "multi") q.answer = [...s.querySelectorAll(`[name="ans-${id}"]:checked`)].map(x => x.value);
      else if (t === "grid") { q.answer = {}; s.querySelectorAll('[name="grid"]').forEach(x => q.answer[x.dataset.row] = x.value); }
      else if (t === "fields") {
        q.fields = {};
        s.querySelectorAll(".f-edit").forEach(x => q.fields[x.dataset.field] = {label: v(x, "f-label"), answer: v(x, "f-answer"),
          accept: v(x, "f-accept").split("\n"), pattern: v(x, "f-pattern").split("\n"), input_hint: v(x, "f-input_hint"),
          items: v(x, "f-items"), auto_grade: v(x, "f-auto_grade")});
      }
      else q.answer = v(s, "answer");
      if (t === "short") { q.accept = v(s, "accept").split("\n"); q.pattern = v(s, "pattern").split("\n"); }
      else if (t === "long" || t === "grid_text") q.accept = v(s, "accept").split("\n");  // 記述式の別解は表示のみ
      const opts = s.querySelectorAll('[name="opt"]');
      if (opts.length) { q.options = {}; opts.forEach(x => q.options[x.dataset.key] = x.value); }
      d.questions[id] = q;
    }
    return d;
  }

  async function send(dryRun) {
    const msg = $("#save-msg");
    msg.textContent = dryRun ? "確認中…" : "保存中…"; msg.style.color = "";
    const r = await fetch(`/api/a/content/${encodeURIComponent(f.dataset.course)}/${encodeURIComponent(f.dataset.ex)}`, {
      method: "POST", headers: {"Content-Type": "application/json", "X-Requested-With": "fetch"},
      body: JSON.stringify({data: collect(), base_hash: f.dataset.hash, dry_run: dryRun})});
    const j = await r.json().catch(() => ({ok: false, error: `エラー（${r.status}）`}));
    if (!j.ok) { msg.textContent = j.error || j.detail || "保存できませんでした"; msg.style.color = "var(--ng)"; return; }
    const pre = $("#diff");
    pre.hidden = !j.diff;
    pre.replaceChildren(...(j.diff || "").split("\n").map(l => el("div", {class: l.startsWith("+") && !l.startsWith("+++") ? "add" : l.startsWith("-") && !l.startsWith("---") ? "del" : "", text: l})));
    const w = j.warnings && j.warnings.length ? `　警告：${j.warnings.join(" / ")}` : "";
    if (!j.changed) { msg.textContent = "変更はありません" + w; return; }
    if (dryRun) { msg.textContent = "下の差分の内容で保存します（まだ保存していません）" + w; return; }
    f.dataset.hash = j.hash; dirty = false;
    msg.textContent = `保存しました（${new Date().toLocaleTimeString("ja-JP")}）` + w + (j.error ? `　読み込みエラー：${j.error}` : "");
    msg.style.color = j.error ? "var(--ng)" : "var(--ok)";
  }
  f.querySelectorAll("[data-try]").forEach(b => b.addEventListener("click", async () => {
    const s = b.closest(".f-edit,.q-edit"), p = s.classList.contains("f-edit") ? "f-" : "", out = s.querySelector(".try-res");
    const lines = n => v(s, n).split("\n").filter(x => x.trim());
    const j = await api("POST", "/api/a/grade-test", {answer: v(s, p + "answer"), accept: lines(p + "accept"), pattern: lines(p + "pattern"), items: v(s, p + "items"), value: v(s, "try")});
    out.replaceChildren(
      j.errors.length ? el("span", {style: "color:var(--ng)", text: j.errors.join(" / ")}) :
      el("b", {style: `color:var(${j.correct ? "--ok" : "--ng"})`}, j.correct ? "○ 正解（" : "× 不正解",
        j.correct && j.pattern ? el("code", {class: "rx", text: j.pattern}) : null, j.correct ? `${j.by}）` : ""),
      el("span", {class: "muted small", text: `　比較した形：${j.normalized.join(" ／ ")}`}));
  }));
  f.querySelectorAll('[name="try"]').forEach(x => x.addEventListener("input", () => { x.rows = Math.min(6, Math.max(1, x.value.split("\n").length)); }));
  f.querySelectorAll('[name="try"]').forEach(x => x.addEventListener("keydown", ev => {
    if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); x.closest(".grade-test").querySelector("[data-try]").click(); }
  }));
  $("#diff-btn").addEventListener("click", () => send(true));
  $("#save-btn").addEventListener("click", () => send(false));
}

// 開催回の画面：上のタブ（#board など）で表示する区画を切り替える。フォーム送信後の #participants なども同じ扱い
function initPanels(map, def) {
  const show = () => {
    const id = map[location.hash.slice(1)] || def;
    for (const p of new Set(Object.values(map))) document.getElementById(p).hidden = p !== id;
    document.querySelectorAll("#panel-tabs a").forEach(a => a.classList.toggle("on", a.dataset.panel === id));
  };
  window.addEventListener("hashchange", () => { show(); window.scrollTo({top: 0}); });
  show();
}
