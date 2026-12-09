# 設問データの出典と確認事項（2026-12-09 作成時点）

3講座の YAML は、スライド（PowerPoint から抽出した本文・ノート）と解答例資料を突き合わせて作成した。
**講座で使う前に、講師が下の「要確認」を確認すること。**値の確認は管理画面「設問データ」→「講座前に確認」でも一覧できる。

資料の場所：`G:\共有ドライブ\全員向け共有フォルダ\DOJO Shot\osint`

---

## OSINT基礎（`content/osint-basic.yaml`、course: osint-basic）

- 元資料：`01_osint_basic.pptx`（現行版）、`01_material/OSINT基礎講座_解答フォーム_解答例.pdf`（現行 Google フォームの解答例＝どの設問がフォームにあるかの正本）、`01_material/osint_basic_*_answer.md`
- 収録：チャレンジ 8（1-1〜1-6、2、3）、ハンズオン 5（1、2、3、4-1、4-2）。計 13 演習・49 問（自動採点 15）
- 収録しなかったもの：非表示スライドのハンズオン5、Inoreader などツール操作のハンズオン、ハッシュアルゴリズムのクイズ（いずれもフォームに設問なし）
- 目安時間はスライドに記載がないため、チャレンジ 7 分、ハンズオン1〜3 は 20 分、4-1・4-2 は 15 分とした

### 出典が食い違った箇所（基本は解答例 PDF を採用）
1. ch1-3・1-4・1-5：スライドのノートは Cloudflare 移行前の古い値（01.dnsv.jp、serial 1677545168 など）。PDF・解答 md の移行後の値を採用
2. ch1-5 Q3：調査対象は remote.armoris.co.jp だが、解答はドメイン armoris.co.jp の TXT（note に記載）
3. ch3 Q1：解答 md の b912abfc… は誤りと判断。スライド・PDF の cf3aee08… は「sample text1」＋改行の値（計算で確認）。改行なしだと 325d6b77… になるため自動採点しない
4. ho1 2-4（CDN の有無）：ノートと解答 md は「使用していない」、PDF は「cloudflare.com でドメインを管理」。answer は前者、PDF の記述を併記
5. ho1：解答 md の設問（www.adamas.work 等）は旧版と判断し、スライド・PDF の 1-1〜2-4 を採用
6. ho2 Q2：md は「システムの被害対象数」、スライド・PDF の「被害内容」を採用
7. ho3 Q4：PDF「判断（仮想）」→ スライドの「判断（仮定）」を採用
8. Drive 上のサンプル（`challenge/sample_mail_header.txt`、`handson/mail/ph-sample-1/2.eml`）は 2023 年版で、解答例の 2025 年版と中身が違う。**演習 VM 上のファイルが 2025 年版であることを要確認**

### 要確認
- ho1 全 8 問：受講者の自社ドメインで答えが変わる。answer は「armoris.jp の場合」の例（自動採点なし）
- ch1-6 Q2（TTL）：設定値 86400 を answer にし自動採点なし
- ho3 Q2・Q3、ho4-2 Q3：whois の結果に依存（43.165.191.24 は解答例でも組織・地域不明）
- 自動採点の別解（accept）は作成者が想定して加えたもの（ch1-1・1-2 の組織名・地域、ch1-3 Q3、ch2 Q3、ho4-2 Q4）。実際の誤答を見て追加する

---

## OSINT基礎（改良版）（`content/osint-basic-v2.yaml`、course: osint-basic-v2）

- 元資料：`01_osint_basic_ハンズオン強化版.pptx`（2026-12-09 13:59 版）、claude.ai で作成した `questions_basic.yaml`（`C:\Users\diabolo\Downloads\osint_form_handoff`）
- 収録：ミニ演習 8、チャレンジ 8、ハンズオン 7、総合演習 4。計 27 演習・88 問（自動採点 29）

### 土台の questions_basic.yaml から変えた点（スライドに合わせた）
- mini-bias-3：仮説A「利用者が入れ替わるクラウドのIPアドレス」の答えを × → －（スライドの解答例どおり）
- mini-bias-2：「その理由」の記述設問 q1_reason を追加。final-3：「根拠」の記述設問 q3_reason を追加
- ミニ演習「数字の正体を確かめる」（mini-serial）を削除（スライドにない）。mini-dns-trace の q4（発展）を削除
- ho3：q2（割り当て組織・国・WHOIS DB）と q3（逆引き）に分割。答えは「整理表(例)」スライドから
- ハンズオン5 を ho5-1（入手したファイルを確かめる）と ho5-2（ハッシュ値から報告をたどる）に分割。ho5-2 に q3「見つからなかった場合」を追加
- 総合演習：状況1「不審メールの報告」、状況2「不審ファイルの確認」にタイトル変更。applicant.eml のパスを `/home/user/training/handson/final/` に
- ho4-1・4-2：.eml のパスを `handson/mail/` に。ho4-2 のタイトルから「（発展）」を外した
- ch1-5：スライドどおり対象を armoris.jp に。答えは 2026-12-09 の dig の値（NS=Cloudflare、MX=Proofpoint（pphosted.com）、SPF=Google、www=Cloudflare の A・逆引きなし）
- ch1-3：有効期限を 2026-12-09 の whois の値 2026/12/31 に更新
- mini-real-domain：選択肢 D は実際にキリル文字 а（U+0430）で始まる文字列にした（表示上は区別できない）
- ho5-1 q1：答え未確定のため auto_grade: false

### スライドと食い違って判断した箇所
1. ch1-3・1-4、mini-dns-trace：スライドのノートは移行前の値（01〜04.dnsv.jp、serial 1677545168）。YAML は 2026-12-09 の whois/dig の値（armoris.co.jp＝emerson/poppy、armoris.jp＝dara/toby）。**スライドのノートは未修正**
2. ho5-1 のパス：「/home/user/training/hash/handson」と「/home/user/training/handson/hash/download.html」が食い違い。そのまま載せ note に「講座前に確認」
3. 総合演習 状況1 のノートの「解答のポイント」は旧版の設問のもの。YAML は解答例スライドに合わせた
4. ho3 の逆引き：整理表(例)は3つとも「設定なし」だが、2026-12-09 の dig -x では 69.10.51.162 に vps3920529.trouble-free.net。210.149.87.120 の whois 組織名は「Thomas of America」（T-CLOUD-2、上位 IIJ）。answer と note に両方記載
5. ho4-2 のノート「5-1 が早く終わった人向け」は 4-1 の誤記とみなした
6. mini-dns-trace・mini-base64 は mode: demo（受講者が自分で実行してもよい。外部 DNS に届かない場合の代替）

### 答えが未確定（要設定）
- ho5-1 q1（配布元の値と一致するファイル）：準備したファイルに合わせて answer を入れ、auto_grade: true にする
- final-3 q1（各通信先の IP・割り当て組織・国）：講座前に確認して記入
- volatile：ch1-1〜1-6、mini-dns-trace、ho3、ho2 のヒントの URL、ho5-2・final-2 の検索結果

---

## OSINT実践（`content/osint-advanced.yaml`、course: osint-advanced）

- 元資料：`02_osint_advanced.pptx`（スライド 333 以降は非表示の付録・旧版のため対象外）、`02_material/02_osint_advanced_*_answer.md`、`02_material/answer/`、claude.ai で改訂した `questions_advanced.yaml`（チャレンジ1-1〜1-3）
- 収録：チャレンジ 26（1-1〜8-2）、ハンズオン 6。計 32 演習・130 問（自動採点 14）
- KeePass の操作練習は設問がないため収録しない
- 目安時間はスライドに記載がないため、チャレンジ 7〜10 分、ハンズオン 25〜30 分

### 出典が食い違った箇所（スライドを優先）
- ch1-2：questions_advanced.yaml は「令和7年」（226件、VPN 61/92）、スライドは「令和8年上半期」（123件、VPN 18/36）→ スライドの値
- ch1-1 q5「通称（ToolShell）」：スライドの問題文に答えが書かれているため削除
- ch1-1〜1-3 の答え：解答 md・PDF は旧版の設問。スライドのノートの解答を使用
- 調査対象がスライドと解答資料で違う（**答えは未確定**）：
  - ch5-1：スライド 150.66.6.78／md 203.145.233[.]234／PDF 61.195.99[.]210
  - ch5-2：スライド 103.75.70.51／md 35.78.83[.]237／PDF 103.140.136[.]16
  - ch6-7：スライド t4uwm.tik-tok-18[.]com／md・PDF mufgyd[.]com
  - ch8-2：スライド No_Name057_16／md BossNaffy8334
- ch6-1 q1（権威 DNS の運用組織）：md は GMO-DNS、PDF と 2026-12 の実際の NS は Cloudflare → CLOUDFLARENET
- ch6-2 q3・q4（証明書の発行日時と CT ログ登録時刻）：md と PDF で 04:32:14 と 05:32:14 が入れ替わっている。crt.sh が応答せず未確定。PDF の値を仮置き
- ch6-3：スライドの「2021年03月」「2023年06月」の表記に合わせた
- 番号のずれ：解答 md の 8＝harpoon、9＝blackbird。スライドの 8-1・8-2（Blackbird）に md の 9-1・9-2 を対応させた。harpoon は表示スライドに演習がないので未収録
- スライドのハンズオン4（メールアドレス）＝ md の「ハンズオン 7」。md の「ハンズオン4」（APT10 の Zheng）は旧版のため不使用

### 答えが未確定（answer は「講座前に確認して記入」、volatile: true）
- ch5-1 全4問、ch5-2 全3問、ch6-7 全3問（スライドも「実施前に確認・記入」）、ch8-2 q1
- ch8-2 q2・q3：旧解答の NoName057(16) と Telegram の URL を仮置き

### 判断した箇所
- ho1（自社の調査）：自社の調査結果は入力させない方針（TLP）。Q1〜Q5 は「使った方法と確認の観点」を問う形にし、q6「気づいた点と対策の提案」は作成時に追加した設問
- ho2：スライドの BASE64 のコードは載せず、復号後のコードをマスクして context に掲載。q4 は SHA-256 で回答・自動採点
- ho5 q1 の攻撃発生時期：md の「2026年上半期」のまま。レポートで要確認
- ho3 q1・q4：スライドの「不審ですか？」「感染しますか？」を二択にした
- 自動採点は時期で変わりにくい値のみ（JVNDB 番号、KEV 追加日、件数、ファイル名、ファミリー名、ハッシュ値など）。日付・サイズ・コンパイル時刻は表記が揺れるので手動判定
