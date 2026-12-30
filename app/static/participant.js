// 受講者画面：講座 → 種類（ミニ演習・チャレンジ・ハンズオン…）→ 演習 を切り替えて回答する。
"use strict";
(() => {
  const $ = s => document.querySelector(s);
  const S = {state: null, course: null, kind: null, ex: null, data: null, values: null, dirty: false, timer: null,
    saving: false, sig: "", note: "", noteDirty: false, noteTimer: null};
  const exUrl = (c, e) => `/api/p/ex/${encodeURIComponent(c)}/${encodeURIComponent(e)}`;
  const LS = k => `tf:${S.state ? S.state.user_id : ""}:${k}`;
  const PREF = document.body.dataset.demo ? "tf:demo:pref" : "tf:pref";  // 操作体験ページは本番の表示位置と分ける
  const pref = JSON.parse(localStorage.getItem(PREF) || "{}");

  S.lastEx = pref.lastEx || {};  // 種類のタブごとに、最後に開いた演習
  function savePref() { localStorage.setItem(PREF, JSON.stringify({course: S.course, kind: S.kind, ex: S.ex, lastEx: S.lastEx})); }

  // 種類のタブを切り替える：表示中の演習がそのタブにないときは、そのタブで最後に開いた演習 → 未提出の最初の演習 → 最初の演習を開く
  async function switchKind(k) {
    S.kind = k;
    const c = currentCourse();
    const exs = c ? c.exercises.filter(e => k === "_all" || e.kind === k) : [];
    if (exs.some(e => e.id === S.ex)) { savePref(); renderNav(); return; }
    const t = exs.find(e => e.id === S.lastEx[`${S.course}/${k}`])
      || exs.find(e => ["none", "draft"].includes(e.status)) || exs[0];
    if (t) return openExercise(t.id);
    await flush(); S.ex = null; savePref(); renderNav();  // 演習がなければ案内の画面
  }

  async function loadState() {
    const st = await api("GET", "/api/p/state");
    S.state = st;
    $("#notice").hidden = !st.event.notice;
    $("#notice").textContent = st.event.notice || "";
    if (!S.course) {
      S.course = (st.courses.find(c => c.id === pref.course) || st.courses[0] || {}).id;
      S.kind = pref.kind || (document.body.dataset.demo ? "_all" : undefined); S.ex = pref.ex;  // 体験ページは全演習を並べて始める
    }
    renderNav();
    // 表示中の演習の状態（解答公開・ヒント・締切）が変わったら読み直す
    const cur = currentCourse() && currentCourse().exercises.find(e => e.id === S.ex);
    if (cur) {
      const sig = [cur.revealed, cur.hints, cur.accepting].join("/");
      if (S.sig && sig !== S.sig && !S.dirty && !S.noteDirty) openExercise(S.ex, true);
      S.sig = sig;
    } else if (S.ex) { S.ex = null; placeholder(); }
  }

  // 演習を選ぶ前の画面：続きの演習と、種類ごとの進み具合
  function placeholder() {
    const c = currentCourse();
    const box = el("div", {class: "welcome"});
    if (!c || !c.exercises.length) {
      box.append(el("h2", {text: "公開されている演習はまだありません"}),
        el("p", {class: "muted", text: "講師が演習を公開すると、ここに表示されます（自動で更新されます）。"}));
      $("#ex").replaceChildren(box); return;
    }
    const open = c.exercises.filter(e => e.accepting);
    const next = open.find(e => e.status === "draft") || open.find(e => e.status === "none");
    const doneAll = c.exercises.filter(e => !["none", "draft"].includes(e.status)).length;
    box.append(el("h2", {text: next ? (next.status === "draft" ? "入力中の演習があります" : "次の演習") : "公開中の演習はすべて提出しました"}),
      el("p", {class: "muted", text: next ? "演習の一覧から選ぶこともできます。入力した内容は自動で保存されます。"
        : `提出 ${doneAll} / ${c.exercises.length}。講師が次の演習を公開するまでお待ちください。`}));
    if (next) box.append(el("div", {class: "next"},
      el("div", {}, el("div", {class: "nm", text: next.title}),
        el("div", {class: "meta", text: [c.kinds.find(k => k.id === next.kind)?.label, next.status === "draft" ? "入力中" : "未着手"].filter(Boolean).join("・")})),
      el("button", {text: next.status === "draft" ? "続きを書く" : "解答を始める", onclick: () => openExercise(next.id)})));
    const kp = el("div", {class: "kprog"});
    for (const k of c.kinds) {
      const exs = c.exercises.filter(e => e.kind === k.id);
      if (!exs.length) continue;
      const done = exs.filter(e => !["none", "draft"].includes(e.status)).length;
      kp.append(el("div", {class: "k", text: k.label}),
        el("div", {class: "tr"}, el("i", {style: `width:${Math.round(100 * done / exs.length)}%`})),
        el("div", {class: "v"}, el("b", {text: String(done)}), ` / ${exs.length}`));
    }
    box.append(el("h3", {text: "種類ごとの提出"}), kp,
      el("div", {class: "rules"},
        el("p", {text: "IP アドレス・URL は誤ってアクセスしないよう「[.]」「[:]」で表記しています。"}),
        el("p", {text: "提出したあとも、受付中なら「修正する」で直せます。講師が解答を公開すると、正誤と解説が表示されます。"})));
    $("#ex").replaceChildren(box);
  }

  const currentCourse = () => S.state.courses.find(c => c.id === S.course);

  function renderNav() {
    const st = S.state;
    const ct = $("#course-tabs");
    ct.replaceChildren();
    ct.hidden = st.courses.length < 2;
    for (const c of st.courses) {
      ct.append(el("button", {class: c.id === S.course ? "on" : "", text: c.title,
        onclick: () => { S.course = c.id; S.kind = null; S.ex = null; S.sig = ""; savePref(); renderNav(); placeholder(); }}));
    }
    const c = currentCourse();
    if (!c) { $("#exlist").replaceChildren(el("li", {class: "muted", text: "公開されている講座はありません"})); return; }
    if (S.kind !== "_all" && !c.kinds.some(k => k.id === S.kind)) S.kind = (c.kinds[0] || {}).id;  // 「すべて」は種類ではないので戻さない
    const kt = $("#kind-tabs");
    kt.replaceChildren(el("button", {class: S.kind === "_all" ? "on" : "", text: "すべて",
      onclick: () => switchKind("_all")}));
    for (const k of c.kinds) {
      const exs = c.exercises.filter(e => e.kind === k.id);
      const done = exs.filter(e => !["none", "draft"].includes(e.status)).length;
      kt.append(el("button", {class: k.id === S.kind ? "on" : "", onclick: () => switchKind(k.id)},
        k.label, el("span", {class: "count", text: `${done}/${exs.length}`})));
    }
    if (S.kind === "_all") kt.firstChild.className = "on";
    const list = $("#exlist");
    list.replaceChildren();
    const exs = c.exercises.filter(e => S.kind === "_all" || e.kind === S.kind);
    if (!exs.length) list.append(el("li", {class: "muted", style: "padding:.6rem", text: "公開されている演習はまだありません"}));
    for (const e of exs) {
      const label = e.score !== null && e.total ? `${e.label} ${e.score}/${e.total}` : e.label;
      list.append(el("li", {}, el("button", {class: e.id === S.ex ? "on" : "", onclick: () => openExercise(e.id)},
        el("span", {class: "t", text: e.title, title: e.title}),
        !e.accepting ? el("span", {class: "badge b-closed", text: "締切"}) : null,
        e.hints ? el("span", {class: "badge b-partial", text: "ヒント"}) : null,
        badge(e.status, label))));
    }
    const total = c.exercises.length, done = c.exercises.filter(e => !["none", "draft"].includes(e.status)).length;
    $("#progress").replaceChildren(el("b", {text: String(done)}), ` / ${total} 演習を提出`, st.courses.length > 1 ? `（${c.title}）` : "");
    $("#progress-bar").style.width = `${total ? Math.round(100 * done / total) : 0}%`;
    if (!S.ex) placeholder();
  }

  async function flush() {
    if (S.dirty && S.data && !S.data.submitted) await save(false);
    if (S.noteDirty) await saveNote();
  }

  async function openExercise(id, keepScroll) {
    if (id !== S.ex) await flush(); else if (S.noteDirty) await saveNote();
    S.ex = id; if (S.kind) S.lastEx[`${S.course}/${S.kind}`] = id; savePref(); renderNav();
    const box = $("#ex");
    try {
      const d = await api("GET", `/api/p/ex/${encodeURIComponent(S.course)}/${encodeURIComponent(id)}`);
      // 通信できずに手元だけに残っていた入力があれば戻す
      const pending = JSON.parse(localStorage.getItem(LS(`${S.course}/${id}`)) || "null");
      if (pending && d.editable && !d.submitted) { Object.assign(d.values, pending); S.dirty = true; }
      S.data = d;
      // メモ：通信できずに手元だけに残っていたものがあれば戻す
      const pn = localStorage.getItem(LS(`note:${S.course}/${id}`));
      S.note = pn !== null ? pn : (d.note || ""); S.noteDirty = pn !== null && pn !== (d.note || "");
      draw();
      if (S.noteDirty) scheduleNote();
      if (S.dirty) scheduleSave();
      // スマホでは一覧の下にある回答欄の先頭へ、広い画面ではページの先頭へ
      if (!keepScroll) matchMedia("(max-width: 860px)").matches ? box.scrollIntoView({block: "start"}) : window.scrollTo({top: 0});
    } catch (e) { box.replaceChildren(el("p", {class: "error", text: e.message})); }
  }

  function draw() {
    const d = S.data, box = $("#ex");
    S.values = renderExercise(box, d, v => { S.values = v; S.dirty = true; setSave("未保存の変更があります…"); scheduleSave(); });
    drawNote(box);
    const act = el("div", {class: "actions"});
    if (d.submitted) {
      act.append(el("span", {}, badge(d.feedback ? d.status : "submitted", d.feedback ? null : "提出済"), ` ${d.submitted_at} に提出しました`));
      if (d.editable) act.append(el("button", {class: "sub", text: "修正する", onclick: reopen}));
    } else if (d.editable) {
      act.append(el("button", {text: "提出する", onclick: submit}),
        el("span", {class: "savestate", id: "savestate", text: "入力内容は自動で保存されます"}));
    }
    if (d.revealed && !d.submitted && d.status !== "none") act.append(el("span", {}, d.status !== "submitted" ? badge(d.status) : null, " 提出前に解答が公開されました"));
    if (!d.accepting) act.append(el("span", {class: "badge b-closed", text: "受付終了"}));
    if (d.revealed) act.append(el("span", {class: "muted", text: "解答が公開されました。自分の回答と見比べてください。"}));
    box.append(act);
  }

  // メモ：採点されない自分用の記録。提出後・締切後・解答公開後も書ける。講師には見えない
  function drawNote(box) {
    const ta = el("textarea", {id: "note", rows: 4, maxlength: 20000,
      placeholder: "調べた IP アドレス・ハッシュ値・URL、途中の気付きなどを書き留められます",
      oninput: () => { S.note = ta.value; S.noteDirty = true; setNoteState("未保存の変更があります…"); scheduleNote(); }});
    ta.value = S.note;
    box.append(el("div", {class: "memo"},
      el("label", {for: "note", class: "memo-h"}, "メモ",
        el("span", {class: "memo-sub", text: "自分だけが見られます。採点されず、提出後も書けます"})),
      ta, el("div", {class: "savestate", id: "notestate", text: S.noteDirty ? "未保存の変更があります…" : "メモは自動で保存されます"})));
  }
  function setNoteState(t) { const s = $("#notestate"); if (s) s.textContent = t; }
  function scheduleNote() { clearTimeout(S.noteTimer); S.noteTimer = setTimeout(saveNote, 1200); }
  async function saveNote() {
    clearTimeout(S.noteTimer);
    const course = S.course, ex = S.ex, body = S.note, key = LS(`note:${course}/${ex}`);
    localStorage.setItem(key, body);
    try {
      const r = await api("PUT", `${exUrl(course, ex)}/note`, {body});
      localStorage.removeItem(key);
      if (S.course === course && S.ex === ex && S.note === body) { S.noteDirty = false; setNoteState(`メモを保存しました（${r.saved_at}）`); }
      return true;
    } catch (e) {
      setNoteState(`メモを保存できませんでした：${e.message}（このブラウザに残しています）`);
      return false;
    }
  }

  function setSave(t) { const s = $("#savestate"); if (s) s.textContent = t; }
  function scheduleSave() { clearTimeout(S.timer); S.timer = setTimeout(() => save(false), 1200); }

  async function save(submit) {
    clearTimeout(S.timer);
    const key = LS(`${S.course}/${S.ex}`);
    const values = S.values || {};
    localStorage.setItem(key, JSON.stringify(values));
    try {
      const r = await api("PUT", `/api/p/ex/${encodeURIComponent(S.course)}/${encodeURIComponent(S.ex)}`, {values, submit});
      localStorage.removeItem(key);
      S.dirty = false;
      setSave(`保存しました（${r.saved_at}）`);
      // 初めて保存した演習は、一覧の状態を「入力中」にする（次の定期更新を待たない）
      const cur = currentCourse() && currentCourse().exercises.find(e => e.id === S.ex);
      if (!submit && cur && cur.status === "none") loadState().catch(() => {});
      return true;
    } catch (e) {
      setSave(`保存できませんでした：${e.message}（入力はこのブラウザに残しています。再度お試しください）`);
      if (submit) alert(`提出できませんでした：${e.message}`);
      return false;
    }
  }

  async function submit() {
    // 見出し付きの欄（fields）：一部の欄だけ空の設問は「入力していない欄がある」として別に数える
    const filled = q => { const v = (S.values || {})[q.id] || {}; return q.fields.filter(f => String(v[f.id] || "").trim()).length; };
    const part = S.data.questions.filter(q => q.fields && filled(q) > 0 && filled(q) < q.fields.length).length;
    const unanswered = S.data.questions.filter(q => {
      if (q.fields) return !filled(q);
      const v = (S.values || {})[q.id];
      return v === undefined || v === null || v === "" || (Array.isArray(v) && !v.length) ||
        (typeof v === "object" && !Array.isArray(v) && !Object.keys(v).length);
    }).length;
    const warn = [unanswered ? `未回答の設問が ${unanswered} 問` : "", part ? `入力していない欄がある設問が ${part} 問` : ""].filter(Boolean).join("、");
    if (warn && !confirm(`${warn}あります。このまま提出しますか？`)) return;
    if (await save(true)) { await loadState(); await openExercise(S.ex, true); }
  }

  async function reopen() {
    try { await api("POST", `/api/p/ex/${encodeURIComponent(S.course)}/${encodeURIComponent(S.ex)}/reopen`); }
    catch (e) { alert(e.message); return; }
    await loadState(); await openExercise(S.ex, true);
  }

  window.addEventListener("beforeunload", e => {
    if (S.noteDirty) saveNote();
    if (S.dirty) save(false);
    if (S.dirty || S.noteDirty) e.preventDefault();
  });
  document.addEventListener("visibilitychange", () => { if (document.hidden) flush(); });
  $("#download")?.addEventListener("click", async e => { e.preventDefault(); await flush(); location.href = "/p/download"; });

  loadState().then(() => { if (S.ex) openExercise(S.ex); }).catch(e => alert(e.message));
  setInterval(() => loadState().catch(() => {}), 10000);
})();
