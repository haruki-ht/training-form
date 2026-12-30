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
- final-3 q1（各通信先の IP・割り当て組織・国）：2026-12-10 に nslookup／whois で確認して解答例と解説を記入（volatile のまま。講座前に値が変わっていないか確認）
- volatile：ch1-1〜1-6、mini-dns-trace、ho3、ho2 のヒントの URL、ho5-2・final-2 の検索結果

---

## OSINT実践（`content/osint-advanced.yaml`、course: osint-advanced）

- 元資料：`02_osint_advanced.pptx`（2026-12-22 更新版。スライド 359 以降は非表示の解答例のため対象外。ただしチャレンジ6-4・6-5 の解答例はそこから採った）、`02_material/old/02_osint_advanced_*_answer.md`、`02_material/old/answer/`（この2つは Google フォーム時代の解答例。2026-12-23 に old へ移動し、今後は更新しない）、claude.ai で改訂した `questions_advanced.yaml`（チャレンジ1-1〜1-3）
- **解答の正はこのフォームの設問データ**（2026-12-23 決定）。スライドのノートの解答例と非表示の解答例スライドは削除予定。スライドとは問題文・調査対象だけをそろえる
- 収録：チャレンジ 25（1-1〜8-2。7-2・8-1 は 2026-12-28 に削除）、ハンズオン 5。計 30 演習・130 問
- 2026-12-28：チャレンジの解説がない・短い 54 問に解説を追加（画面のどこで確認するか、値の意味、防御への使い方、注意点）。講師が答えを確認したあとに追加したもの
- 2026-12-28：7-2（iseto.co.jp）・8-1（hirox246）を削除。7-1・8-2 は件数を数える設問をやめ、結果を読んで判断する設問に作り直し（7-1：調査対象を adamas.work からチャレンジ2-3 の配布元 laforetlanguages.com に変更し、IP の割り当て組織・名前からの用途の推測・名前解決できない理由。解答例は 2026-12-28 の講師の subfinder の結果、8-2：グループ名・活動・ほかの SNS・監視の効用）。スライド 305・306・313・314 は要更新
- 2026-12-22 の資料更新で組み替え（実践講座の開催回はまだないため、演習 ID も新しい番号に合わせた）
  - 章6：Whoxy（旧6-3）・WhatsMyName（旧6-4）を削除し、6-3 abuse.ch・6-4 GreyNoise・6-5 AbuseIPDB を追加。Triage は 6-6（ch6-6-1・6-6-2）、ATT&CK は 6-7、urlscan.io は 6-8 に繰り下げ
  - ハンズオン：旧1（自社の調査）と旧4（メールアドレスの調査）を削除。1＝ClickFix（旧2）、2＝不審メール（検体を Phantom Stealer に差し替え）、3＝アクセス元 IP アドレスの調査（新規）、4＝Kimsuky（旧5、Q5・Q6 を整理）、5＝Gunra（旧6 の Phobos を差し替え）
  - 答えはスライドのノートと非表示の解答例スライドから。ノートで「講座前に確認」となっているものは answer を「講座前に確認して記入」にした
- KeePass の操作練習は設問がないため収録しない
- 目安時間はスライドに記載がないため、チャレンジ 7〜10 分、ハンズオン 25〜30 分

### 出典が食い違った箇所（スライドを優先）
- ch1-2：questions_advanced.yaml は「令和7年」（226件、VPN 61/92）、スライドは「令和8年上半期」（123件、VPN 18/36）→ スライドの値
- ch1-1 q5「通称（ToolShell）」：スライドの問題文に答えが書かれているため削除
- ch1-1 q1：JVN iPedia の休止に伴い、2026-12-23 に「JVNDB 番号」から「悪用を最初に報告した組織と、その報告日」へ差し替え（スライドも同日更新）。スライドのノートの答えは 7/18 だが、Eye Security のブログ（labs.eye.security/sharepoint-under-siege）では検知が 7/18 夕方、公開が 7/19 02:00 UTC のため、どちらの日付も正解にした
- ch1-1〜1-3 の答え：解答 md・PDF は旧版の設問。スライドのノートの解答を使用
- 調査対象がスライドと解答資料で違う（ch5-1・ch5-2 は 2026-12-23 に Shodan で確認して記入済み。ほかは**答えは未確定**）：
  - ch5-1：スライド 150.66.6.78／md 203.145.233[.]234／PDF 61.195.99[.]210
  - ch5-2：スライド 103.75.70.51／md 35.78.83[.]237／PDF 103.140.136[.]16
  - ch6-8：スライド t4uwm.tik-tok-18[.]com／md・PDF mufgyd[.]com
  - ch8-2：スライド No_Name057_16／md BossNaffy8334
- ch6-1 q1（権威 DNS の運用組織）：md は GMO-DNS、PDF と 2026-12 の実際の NS は Cloudflare → CLOUDFLARENET
- ch6-2 q3・q4（証明書の発行日時と CT ログ登録時刻）：2026-12-23 に crt.sh で確認（04:32:14／05:32:14 UTC）。解答 PDF の値が正しく、md は逆だった
- 番号のずれ：解答 md の 8＝harpoon、9＝blackbird。スライドの 8-1・8-2（Blackbird）に md の 9-1・9-2 を対応させた。harpoon は表示スライドに演習がないので未収録

### 答えが未確定（answer に「講座前に確認」が残っている設問。2026-12-23 時点）
- ch6-3 全4問：2026-12-25 に講師が MalwareBazaar・URLhaus・VirusTotal の画面で確認して記入
- ch6-4 q1〜q3：2026-12-25 に講師が GreyNoise の画面で確認して記入（q3 の Tags の CVE-2014-8391 は CVE-2014-8361 の誤記として修正）
- ログインや自動アクセスの制限のため確認できなかったもの：ch6-8 q2・q3（urlscan.io）、ho2 q5（サンドボックスの通信先）、ho3 q3（AbuseIPDB）・q5（URLhaus・MalwareBazaar）、ho5 q4 の一部（GreyNoise・AbuseIPDB）・q5（VirusTotal・MalwareBazaar）
- ツールの実行が必要なもの：なし（ch7-1・ch8-2 は 2026-12-28 に講師の実行結果で記入）
- ho3 q2 の ②（GreyNoise）。② は 2026-12-23 に 198.20.69[.]74 から 71.6.165[.]200（census12.shodan.io）へ差し替え（旧 IP アドレスは Shodan のものと確認できなくなったため）
- ch8-2 q3：2026-12-28 に講師が Blackbird を実行して記入（X・Twitter archived tweets・Telegram の3件）
- ch3-2 q2・q4：2026-12-23 に調査対象を差し替え。現在のレジストラは RDAP（GMO／Onamae.com、2026-01-22 登録）の値。q4 の悪用時期 2025/03 は DomainTools のレポートが参照する時期（ユーザ指定）。このドメインを使った時期そのものの記載ではない

### 判断した箇所
- ho1（ClickFix）：スライドの BASE64 のコードは載せず、復号後のコードをマスクして context に掲載。q4 は SHA-256 で回答・自動採点
- ho4 q1 の攻撃発生時期：スライドのノートの「2026年前半」。q3・q4 はノートが「講座前に確認」のため旧解答（md）の値を残した
- ho4 q2・q3：レポートは国ごとのファイルの対応を明記していない。2026-12-30 に表（grid_text）に変更し、日本語のファイル3つと、それぞれの通信先を解答とした
- ho2 q1：スライドの「不審ですか？」を二択にした
- ho3：5つの IP アドレスを行にした表（grid_text）で答えさせる。q6 の対応は「ブロック・監視・対応不要」を自由記述にした（② は「対応不要または監視」で1つに決まらないため）
- 自動採点は時期で変わりにくい値のみ（KEV 追加日、件数、ファミリー名、ハッシュ値など）。日付・サイズ・コンパイル時刻は表記が揺れるので手動判定

## 入力欄の区切り方の案内（2026-12-23 追加）

同じ種類の値を複数答える短文の設問に、カンマ区切りの案内（input_hint）を付けた。採点のルールは変えていない（items の設問はスペース・読点・改行でも正解）。
日時とタイムゾーン（Date ヘッダの値そのものにカンマが入る）、レジストラ名や X-Mailer など値が1つの設問には付けない。

## 項目ごとに欄を分けた設問（2026-12-23）

違う項目をまとめて聞く 17 問を `type: fields`（1問の中に見出し付きの欄を並べる）に変えた。下の表の正規表現の説明は、この 17 問については分ける前のもので、現在の条件は YAML の fields を見ること。

- 実践：ch1-1 q1・q2、ch1-2 q3、ch1-3 q1
- 基礎：ch1-3 q1、ch2 q1・q4、ho4-1 q1・q3、ho4-2 q1
- 基礎（改良版）：ho2 q1、ch1-3 q1、ch2 q1・q4、ho4-1 q3、final-1 q4（「サービスの内容」の欄は採点しない）

- 要採点（講師が ○／× を付ける）：実践 ch2-1 q5・ch2-2 q3・ch2-3 q2「登録時のファイル名」。VirusTotal に複数の名前が並び、後から変わることがあるため（2026-12-23）

## 正規表現・複数の値による自動採点（2026-12-09 追加）

正規表現（pattern）と複数の値（items）を使えるようにしたのに合わせて、自動採点していなかった短文の設問を自動採点にした。
判定の条件は YAML の pattern／items／accept。「講座前確認」が ○ の設問は値が変わりうるので、講座前に確認し、変わっていたら管理画面の編集画面で正規表現を直す。
正規表現は「必要な値が含まれていれば正解」とし、表記の揺れ（日付の書き方、[.] 表記、ラベルの有無、改行・カンマ区切り）は許している。外れた回答は講師が ○ を付けて直す。


### OSINT基礎

| 設問 | 内容 | 方法 | 正解になる例 | 不正解になる例 | 講座前確認 |
|---|---|---|---|---|---|
| ch2 q1 | 送信元/送信先メールアドレスを確認してください | 正規表現 | from-addr@armoris.jp / to-addr@yahoo.co.jp ／ 送信元 from-addr@armoris.jp ⏎ 送信先 to-addr@yahoo.co.jp | from-addr@armoris.jp |  |
| ch2 q2 | 送信日時とタイムゾーンを確認してください | 正規表現 | Date: Mon, 26 May 2025 17:07:08 +0900 ／ 2025/05/26 17:07:08 JST | 17:07:08 +0900 ／ 2025/05/26 17:07:08 |  |
| ch3 q1 | SHA256でハッシュ値の取得を実施 | 正規表現 | cf3aee08e3728c63e10ea0918d2b644502909cdd4a35eabe5efb39e36f172f4b ／ 325D6B77BBAB57535074D8E3EFC6843E3DCBDD0BC03EBB061752714B4B84D9B2 ／ SHA256: cf3aee08e3728c63e10ea0918d2b644502909cdd4a35eabe5efb39e36f172f4b | 74f4b3c036bfbf82ad40422469c7cf751875533ce7976d799d77f245c689a97b |  |
| ch3 q3 | SHA256でハッシュ値の再取得を実施（値が変化する事を確認する） | 正規表現 | 74f4b3c036bfbf82ad40422469c7cf751875533ce7976d799d77f245c689a97b ／ 94ddf118ac71cf8551e3eae7fa7500bb2b7b0f89e12d3a602f86603a4b696bab | cf3aee08e3728c63e10ea0918d2b644502909cdd4a35eabe5efb39e36f172f4b |  |
| ho4-1 q1 | 送信元メールアドレスおよびドメインを確認してください | 正規表現 | Amazon.kazu.break@pivq[.]com／pivq[.]com ／ amazon.kazu.break@pivq.com | pivq.com ／ Amazon.co.jp |  |
| ho4-1 q2 | 送信日時とタイムゾーンを確認してください | 正規表現 | Fri, 23 May 2025 23:16:04 +0000 ／ 2025/05/24 08:16:04 JST ／ 日本時間 2025年5月24日 8:16 | 23:16:04 +0000 ／ 2025/05/24 23:16 |  |
| ho4-2 q1 | 送信元メールアドレスおよびドメインを確認してください | 正規表現 | 佐川急便株式会社 <notice.mojiwd@service.ftgyvyy[.]cn>／service.ftgyvyy[.]cn | service.ftgyvyy.cn |  |
| ho4-2 q2 | 送信日時とタイムゾーンを確認してください | 正規表現 | Thu, 22 May 2025 06:31:33 +0800 ／ 2025/05/22 07:31:33 JST | 06:31:33 ／ 2025/05/23 07:31 |  |
| ch1-6 q2 | 1. のTTL値の確認 | 正解と一致 | 86400 | 6573 | ○ |
| ch2 q4 | 送信元IPアドレスと逆引き結果を確認してください | 正規表現 | 121.2.168.222／p7902a8de.tokynt01.ap.so-net.ne.jp. | 121.2.168.222 | ○ |
| ho4-1 q3 | 送信元IPアドレスの割り当て組織/地域を確認してください | 正規表現 | TASCOM TELECOMUNICAÇÕES LTDA／ブラジル ／ tascom, BR | TASCOM | ○ |

### OSINT基礎（改良版）

| 設問 | 内容 | 方法 | 正解になる例 | 不正解になる例 | 講座前確認 |
|---|---|---|---|---|---|
| ho2 q1 | 公式発表（一次情報）を探し、最初の公表日と発表者を確認してください | 正規表現 | 2024年6月9日、株式会社KADOKAWA ／ KADOKAWA 2024/06/09 | 2024年6月8日 KADOKAWA ／ 2024年6月9日 |  |
| ch2 q1 | 送信元／送信先メールアドレス | 正規表現 | from-addr@armoris.jp／to-addr@yahoo.co.jp | to-addr@yahoo.co.jp |  |
| ch2 q2 | 送信日時とタイムゾーン | 正規表現 | Mon, 26 May 2025 17:07:08 +0900 | Mon, 26 May 2025 17:07:08 |  |
| ho4-1 q2 | 送信日時とタイムゾーンを確認し、日本時間に直してください | 正規表現 | Fri, 23 May 2025 23:16:04 +0000 → 2025/05/24（土）08:16:04 JST ／ 2025-05-24 8:16 | Fri, 23 May 2025 23:16:04 +0000 |  |
| ho4-1 q4 | 本文内の URL のドメインを確認してください（アクセスはしない） | 正規表現 | gybqx[.]cn ／ http://gybqx.cn/xxx | gybqx.com |  |
| ho4-2 q2 | 送信日時とタイムゾーンを確認し、日本時間に直してください | 正規表現 | Thu, 22 May 2025 06:31:33 +0800 → 2025/05/22（木）07:31:33 JST | Thu, 22 May 2025 06:31:33 +0800 |  |
| ch3 q1 | SHA256（sample text1 を入力した場合） | 正規表現 | cf3aee08e3728c63e10ea0918d2b644502909cdd4a35eabe5efb39e36f172f4b ／ 325d6b77bbab57535074d8e3efc6843e3dcbdd0bc03ebb061752714b4b84d9b2 | 74f4b3c036bfbf82ad40422469c7cf751875533ce7976d799d77f245c689a97b |  |
| ch3 q2 | SHA256（sample text2 を次の行に追記した場合） | 正規表現 | 74f4b3c036bfbf82ad40422469c7cf751875533ce7976d799d77f245c689a97b ／ 94ddf118ac71cf8551e3eae7fa7500bb2b7b0f89e12d3a602f86603a4b696bab | cf3aee08e3728c63e10ea0918d2b644502909cdd4a35eabe5efb39e36f172f4b |  |
| final-1 q3 | 送信日時とタイムゾーンを確認してください | 正規表現 | Mon, 7 Dec 2026 09:12:40 +0800 ／ 日本時間 10:12:40 | 09:12:40 |  |
| final-1 q4 | 本文のリンク先のドメインと、それがどのようなサービスかを答えてください（アクセスはしない） | 正規表現 | drive.google.com（Google ドライブ） ／ drive[.]google[.]com | google.com |  |
| ch1-3 q3 | 技術連絡担当者の最終更新日 | 正規表現 | 2024/05/31 16:30:58 (JST) ／ 2024-05-31 | 2024/05/30 | ○ |
| ch1-5 q1 | NSレコード：DNSを運用している事業者 | 正規表現 | Cloudflare ／ dara.ns.cloudflare.com | Google | ○ |
| ch1-5 q2 | MXレコード：利用しているメールサービス | 正規表現 | Proofpoint ／ mxa-00729401.gslb.pphosted.com | Google | ○ |
| ch1-6 q2 | 1. のTTL値 | 正解と一致 | 86400 | 6573 | ○ |
| ch1-6 q3 | ドメインのNSレコード | 複数の値（順不同）＋正規表現 | ns0.dynu.com ⏎ ns1.dynu.com ⏎ ns2.dynu.com ⏎ ns3.dynu.com ⏎ ns4.dynu.com ⏎ ns5.dynu.com ⏎ ns6.dynu.com ／ ns0〜ns6.dynu.com ／ ns6.dynu.com, ns5.dynu.com, ns4.dynu.com, ns3.dynu.com, ns2.dynu.com, ns1.dynu.com, ns0.dynu.com | ns0.dynu.com ／ ns0.dynu.com ns1.dynu.com | ○ |
| ch2 q4 | 送信元IPアドレスと逆引き結果 | 正規表現 | 121.2.168.222 ⏎ p7902a8de.tokynt01.ap.so-net.ne.jp | p7902a8de.tokynt01.ap.so-net.ne.jp | ○ |
| ho4-1 q3 | 送信元 IP アドレス（Received）の割り当て組織・国を確認してください | 正規表現 | 177.136.37.232：TASCOM TELECOMUNICAÇÕES LTDA（ブラジル） | ブラジル | ○ |

### OSINT実践

| 設問 | 内容 | 方法 | 正解になる例 | 不正解になる例 | 講座前確認 |
|---|---|---|---|---|---|
| ch1-1 q1 | 悪用を最初に報告した組織と、その報告日 | 正規表現 | Eye Security／2025年7月18日 ／ EyeSecurity 2025-07-19 | Eye Security ／ Microsoft 2025/7/19 |  |
| ch1-1 q2 | CVSS スコアと影響を受ける製品の範囲 | 欄ごとの正規表現 | 9.8 ／ SharePoint Server 2016, 2019, Subscription Edition（SE・サブスクリプション エディションも可） | 3製品のどれかがない ／ SharePoint Online を含む |  |
| ch1-1 q4 | GitHub で最初に PoC が公開された時期 | 正規表現 | 2025/07/21 ／ 7月下旬 | 2025年7月 ／ 2025/7/20 | ○ |
| ch1-2 q1 | 資料が掲載されている警察庁 Web サイトの URL | 正規表現 | 令和8年上半期の PDF の URL ／ 掲載ページ（/publications/statistics/cybersecurity/） | 令和7年など別の版の PDF ／ https://www.npa.go.jp/ | ○ |
| ch1-2 q3 | 令和8年上半期のランサムウェアの感染経路で最も多いものとその件数（2026-12-23 に「割合」から変更） | 欄ごとの正規表現 | VPN 機器 ＋ 18件 | 61件（令和7年） ／ 293件（過去5年） |  |
| ch1-3 q1 | 製品名と、何のログイン画面か | 欄ごとの正規表現 | FortiGate・フォーティゲート（Foritgate などの打ち間違いも可） ＋ SSL-VPN・リモートアクセス | Pulse Secure ／ 管理画面 |  |
| ch2-1 q3 | ファイルの初回登録日 | 正規表現 | 2019-04-23 11:50:40 UTC ／ 2019/4/23 | 2019-04-24 |  |
| ch2-1 q4 | ファイルサイズ | 正規表現 | 58.92 KB（60338 bytes） ／ 60,338 ／ 58.92KB | 59 KB |  |
| ch2-1 q6 | ファイルのダウンロード先 URL | 正規表現 | http[:]//news-medias[.]ru/report.exe ／ http://news-medias.ru/report.exe | news-medias.ru |  |
| ch2-2 q1 | ファイルタイプ（形式） | 正規表現 | Win32 EXE ／ PE32 executable | DLL ／ Excel |  |
| ch2-2 q2 | コンパイルタイム | 正規表現 | 2017-11-30 23:09:28 UTC | 2017-11-30 |  |
| ch2-2 q4 | 実行時に作成されるファイル名 | 正規表現 | C:\Documents and Settings\Administrator\Application Data\Microsoft\Apph0_36\aaclr_35.exe ／ aaclr_35.exe | Apph0_36 |  |
| ch2-3 q1 | ファイルタイプ（形式） | 正規表現 | MS Excel Spreadsheet ／ xls | Word |  |
| ch2-3 q3 | ファイル作成日 | 正規表現 | 2015-06-05 18:17:20 UTC | 2015-06-06 |  |
| ch2-3 q4 | ファイルダウンロード先の URL | 正規表現 | http[:]//actividades.laforetlanguages[.]com/wp-admin/BlkdOKDXL/ | laforetlanguages.com |  |
| ch6-7 q1 | 本攻撃者グループの情報の作成日を確認してください | 正規表現 | 2019年9月23日 ／ 23 September 2019 ／ September 23, 2019 | 2019年9月24日 |  |
| ch6-7 q3 | 「2.」の名前を付けたセキュリティベンダを特定してください | 正規表現 | CrowdStrike ／ Microsoft（Brass Typhoon・BARIUM。2026-12-28 追加） | Mandiant |  |
| ho1 q1 | Q1. 対象ドメインが登録された日時を確認してください | 正規表現 | 2025/11/24 ／ 2025-11-24T10:00:00Z | 2025/11/25 |  |
| ch2-1 q2 | TrendMicro 社の検知結果 | 正規表現 | Trojan.JS.URSNIF.SMMR2 | URSNIF | ○ |
| ch2-4 q1 | 割当てられていた IP アドレス | 正規表現 | 108.160.132[.]108 | 108.160.132.10 | ○ |
| ch2-4 q2 | ドメインのレジストラ | 正規表現 | PDR Ltd. d/b/a PublicDomainRegistry.com ／ PublicDomainRegistry | GoDaddy | ○ |
| ch2-4 q3 | 「1.」の IP アドレスの割当先組織 | 正規表現 | AS-CHOOPA ／ Choopa, LLC | Vultr | ○ |
| ch3-1 q1 | ドメインに割り当てられていた IP アドレス | 正規表現 | 118.27.125[.]235 | 118.27.125.23 | ○ |
| ch3-1 q2 | IP アドレスの割り当て地域と組織 | 欄ごとの正規表現 | 日本 ／ JP ＋ GMO Internet | United States | ○ |
| ch3-1 q3 | 親ドメインを管理する DNS サーバ | 正規表現（2つとも必要） | sv.madame.jp、dns2.lolipop.jp | 片方だけ | ○ |
| ch3-1 q5 | 関連する攻撃者グループ | 正規表現 | Kimsuky | BlackTech | ○ |
| ch3-2 q1 | IP アドレスと割り当て地域（2026年） | 欄ごとの正規表現 | 160.16.200[.]77 ＋ 日本 | 160.16.200.7 | ○ |
| ch3-2 q3 | ドメインを管理する DNS サーバ（現在） | 正規表現（1つ以上） | ns1.value-domain.com | ns1.changeip.com | ○ |
| ch3-2 q4 | 攻撃者グループと悪用時期（時期は採点しない） | 欄ごとの正規表現 | Salt Typhoon ／ GhostEmperor ／ Earth Estries | BlackTech | ○ |
| ch4-1 q1 | 最初に観測された A レコードと割り当て組織 | 欄ごとの正規表現（IP は4つのうち1つ以上） | 144.217.254[.]3 ＋ OVH | 144.217.254.90 | ○ |
| ch4-1 q3 | A レコードの変化と理由（理由は採点しない） | 欄ごとの正規表現 | Cloudflare ／ 104.17.37.137 | AWS | ○ |
| ch5-1 q1 | 稼働するサービスおよびポート番号 | 正規表現（すべて必要） | 80,3389 | 80 | ○ |
| ch5-1 q2 | Windows Server のバージョン | 正規表現 | Windows Server 2022 | Windows Server 2019 | ○ |
| ch5-1 q3 | コンピュータ名 | 正規表現 | WIN-KU81Q66GR01 | WIN-8071DNL45PI | ○ |
| ch5-1 q4 | ログイン画面のユーザ名 | 正規表現 | Administrator | admin | ○ |
| ch5-2 q1 | 稼働するサービスおよびポート番号 | 正規表現（すべて必要） | 22、80、443 | 80、443 | ○ |
| ch5-2 q2 | OpenSSH のバージョン | 正規表現 | OpenSSH_9.6p1 | OpenSSH 8.7 | ○ |
| ch5-2 q3 | 一番古い年度の CVE 番号 | 正規表現 | CVE-2007-4723 | CVE-2009-0796 | ○ |
| ch6-1 q1 | 権威 DNS サーバを運用する組織を確認してください | 正規表現 | CLOUDFLARENET（Cloudflare） ／ Cloudflare | Microsoft | ○ |
| ch6-1 q2 | メールサーバを運用する組織を確認してください | 正規表現 | MICROSOFT-CORP-MSN-AS-BLOCK ／ Microsoft | Cloudflare | ○ |
| ch6-1 q4 | 153.127.48.250 の稼働ポートを確認してください | 正規表現 | 22/TCP、80/TCP、443/TCP ／ 22 ⏎ 80 ⏎ 443 | 80, 443 | ○ |
| ch6-2 q2 | ホスト「www」の発行者（Issuer）を確認してください | 正規表現 | C=US, O=Google Trust Services LLC, CN=GTS CA 1D4 ／ GTS CA 1D4 | Let's Encrypt | ○ |
| ch6-7 q2 | 本攻撃者グループの別名を確認してください | 正規表現 | Wicked Panda ／ Brass Typhoon ／ BARIUM ／ Winnti Group | APT41 | ○ |
| ch6-7 q4 | 本攻撃者グループによる攻撃を最後に確認した（情報を公開した）セキュリティベンダを確認してください | 正規表現 | Mandiant ／ Google Mandiant | CrowdStrike | ○ |
| ch6-7 q5 | 「4.」の攻撃はどこの組織をターゲットにしていたか確認してください | 正規表現 | 海運・物流 ／ メディア ／ テクノロジー ／ automotive（どれか1つで正解。2026-12-28 に DUST（2024-07）へ更新、旧答え：米国の州政府） | 米国の州政府 | ○ |
| ch8-2 q1 | SNS アカウントを確認して、攻撃者グループ名を解答してください | 正規表現 | NoName057(16) ／ NoName057 | Killnet | ○ |
| ho1 q2 | Q2. 対象ドメインに割り当てられた IP アドレスを確認してください（2025年） | 正規表現 | 88.214.50[.]121 | 88.214.50.12 | ○ |
| ho1 q3 | Q3. 対象ドメインに発行された SSL/TLS 証明書の有効期間を確認してください | 正規表現 | 2025-11-24 11:13:01 〜 2026-02-22 11:13:00（UTC） ／ 2025/11/24～2026/2/22 | 2025-11-24 | ○ |

自動採点にしなかった短文：「講座前に確認して記入」のままの設問（実践 ch7-1 Q1・Q2、8-2 Q3）、件数など毎回変わる値（実践 ch5-3・5-4・6-2 Q1、ch2-1 Q1）、受講者ごとに答えが変わる設問（基礎 ho1、実践 ch1-3 Q2 など）、時期の目安や記述的な答え（基礎 ch1-3 Q1 の旧値 など）。
