// 操作体験ページ（/demo）：受講者画面（participant.js）の通信先を、このブラウザの中の保存に差し替える。
// 入力・提出はサーバに記録しない。提出したときだけ、本番と同じ判定で採点してもらう（/api/demo/grade）。
"use strict";
(() => {
  const KEY = "tf:demo:v1";
  const serverApi = api;
  let course = null;
  const load = () => JSON.parse(localStorage.getItem(KEY) || "{}");
  const store = s => localStorage.setItem(KEY, JSON.stringify(s));
  const stamp = () => {
    const d = new Date(), p = n => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  };
  const answered = v => !(v === undefined || v === null || v === "" || (Array.isArray(v) && !v.length) ||
    (typeof v === "object" && !Array.isArray(v) && !Object.values(v).some(x => typeof x === "object" ? Object.values(x).some(Boolean) : x)));

  function status(st) {
    if (st && st.submitted) return st.result.status;
    return st && Object.values(st.values || {}).some(answered) ? "draft" : "none";
  }
  const LABEL = {none: "未着手", draft: "入力中", submitted: "提出済", correct: "正解", partial: "一部正解", wrong: "不正解", pending: "採点待ち", checked: "確認済み"};

  async function handle(method, url, body) {
    if (!course) course = await serverApi("GET", "/api/demo/course");
    const s = load();
    const m = url.match(/^\/api\/p\/ex\/[^/]+\/([^/]+)(\/reopen|\/note)?$/);
    const ex = m && course.exercises.find(e => e.id === decodeURIComponent(m[1]));
    if (url === "/api/p/state") {
      return {event: {name: "操作の体験", notice: ""}, user_id: "demo", courses: [{
        id: course.id, title: course.title, kinds: course.kinds, exercises: course.exercises.map(e => {
          const st = s[e.id], stt = status(st), shown = st && st.submitted;
          return {id: e.id, kind: e.kind, title: e.title, chapter: e.chapter, minutes: e.minutes, mode: e.mode,
            accepting: true, revealed: false, hints: e.hints.length, status: stt, label: LABEL[stt],
            score: shown ? st.result.score : null, total: shown ? st.result.total : null};
        })}]};
    }
    if (!ex) throw new Error("演習がありません");
    const st = s[ex.id] || {values: {}, submitted: false};
    if (method === "GET") {
      return {...ex, course: course.id, values: st.values, note: st.note || "", status: status(st), submitted: st.submitted,
        submitted_at: st.submitted_at || "", editable: true, accepting: true, revealed: false,
        feedback: st.submitted ? st.result.feedback : null, score: st.submitted ? st.result.score : undefined,
        total: st.submitted ? st.result.total : undefined};
    }
    if (method === "PUT" && m[2] === "/note") {  // メモ
      st.note = String(body.body || ""); s[ex.id] = st; store(s); return {ok: true, saved_at: stamp()};
    }
    if (method === "POST" && m[2] === "/reopen") {  // 修正する
      st.submitted = false; s[ex.id] = st; store(s); return {ok: true};
    }
    if (method === "PUT") {
      if (st.submitted && !body.submit) throw new Error("提出済みです。修正するときは「修正する」を押してください");
      st.values = Object.assign({}, st.values, body.values || {});
      if (body.submit) {
        st.result = await serverApi("POST", "/api/demo/grade", {exercise_id: ex.id, values: st.values});
        st.submitted = true; st.submitted_at = st.result.submitted_at;
      }
      s[ex.id] = st; store(s);
      return {ok: true, saved_at: stamp()};
    }
    throw new Error("この操作は体験ページではできません");
  }

  // form.js の api（グローバル関数）を置き換える。participant.js は呼ぶたびにこの名前で参照する
  window.api = (method, url, body) => url.startsWith("/api/p/") ? handle(method, url, body) : serverApi(method, url, body);

  document.getElementById("demo-reset").addEventListener("click", () => {
    if (!confirm("体験で入力・提出した内容をすべて消して、最初からやり直しますか？")) return;
    Object.keys(localStorage).filter(k => k.startsWith("tf:demo:")).forEach(k => localStorage.removeItem(k));
    location.reload();
  });
})();
