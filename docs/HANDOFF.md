# トレーニング解答フォーム 引継資料

作成：2026-12-09　リポジトリ：https://github.com/haruki-ht/training-form
本番：http://172.20.100.39/（受講者）、http://172.20.100.39/admin（管理者）

---

## 1. 目的と経緯

OSINT トレーニング（基礎・実践）の演習の回答を、Google フォームから自前の解答フォームに置き換える。
claude.ai での検討結果（`C:\Users\diabolo\Downloads\osint_form_handoff\osint_form_handoff\HANDOFF.md`。以下「検討資料」）を引き継いで実装した。ねらいは次の3つ。

1. 設問・選択肢・正解・解説を YAML 1か所で管理する（Git で履歴を残す）
2. 講師が「誰がどこまで終わったか」「どの問題で間違いが多いか」を一目で分かるようにする
3. 講師は授業中に回答を一つずつ読まない（数と傾向だけを見る）

## 2. 要件と対応

| 要件（依頼） | 実装 |
|---|---|
| トレーニングごとに切り替え | 開催回に講座を複数登録でき、受講者・講師の画面上部のタブで切り替え |
| チャレンジ／ハンズオン／ミニ演習の切り替え | 講座内の「演習の種類」タブ（総合演習も含む。講座ごとに独自の種類も定義可能） |
| 管理者と解答者を分ける | 受講者画面（`/`）と管理画面（`/admin`、ユーザ名＋パスワード）を分離 |
| 解答者はユーザIDだけでログイン | 開催回ごとに登録した ID で、パスワードなしでログイン（全角・大文字も正規化） |
| 管理者が進行を把握 | 進捗ボード（受講者×演習、色分け・提出率、5秒更新）、演習ごとの提出数・経過時間・回答分布・正答率・よくある誤答 |
| 最後に自分の解答を HTML でダウンロード | 受講者画面右上。外部ファイルなしの1枚の HTML。公開済みの演習は答え・解説付き |
| OSINT 以外のコンテンツを容易に追加 | `content/` に YAML を1ファイル置くだけ。`content/_template.yaml`（OSINT 以外の例）と `docs/CONTENT_GUIDE.md` |
| 再現環境を容易に構築 | Docker Compose 1コンテナ（SQLite）。`deploy/server-setup.sh` → `deploy/deploy.sh` の2手順 |

### その他、運営のために入れた機能
- 入力の自動保存（サーバ＋ブラウザ内の控え。再読み込み・通信断でも消えない）
- 演習ごとの 表示／非表示・受付／締切・解答公開、ヒントの段階公開、種類ごとの一括操作
- 提出直後に正誤を出すか、講師の公開まで出さないかを開催回ごとに選択
- 経過時間タイマー（目安時間の超過を赤表示）
- 投影用画面（分布を大きく表示。解答公開前は正解・正答率を映さない）
- 記述回答の一覧（開いたときだけ表示）と講師の手動判定（○／×）、提出の差し戻し
- 設問データの画面編集（YAML に書き戻し、ダウンロードして GitHub に反映。配置は画面で編集したファイルを上書きしない）
- 要採点の指定（YAML の `review` と管理画面。管理画面の指定は review_flags テーブル）と、進捗ボードの「採点待ち」表示・新しい提出の強調
- 受講者画面へのお知らせ表示
- 回答の CSV 出力（Excel 用 BOM 付き）
- 講師用の解答一覧（印刷・Markdown 出力）、講座前に確認が必要な値（volatile）の一覧、受講者画面のプレビュー
- 保存期限の設定と期限切れの表示・削除、リハーサル後の回答だけの消去
- 管理者の複数登録、操作記録（監査ログ）、ログイン失敗の制限、日次バックアップ
- IoC をリンクにしない（すべて文字として表示）、正解・解説は公開前に受講者へ送らない

## 3. 構成

```
training-form/
├── app/
│   ├── main.py        画面とAPI（FastAPI）
│   ├── service.py     演習の状態・採点・進捗ボード・集計
│   ├── content.py     YAML の読み込み・検証・採点（python -m app.content で検証）
│   ├── content_edit.py 管理画面からの設問データの編集（ruamel.yaml でコメントを保ったまま YAML に書き戻す）
│   ├── db.py          SQLite（スキーマはここ）
│   ├── export.py      CSV・受講者の解答 HTML・解答一覧 Markdown
│   ├── manage.py      管理コマンド（管理者追加・バックアップ・期限切れ削除）
│   ├── templates/     画面（Jinja2）
│   └── static/        CSS・JS（ビルド不要の素の JS）
├── content/           設問データ（1ファイル＝1講座）。_template.yaml はひな形
├── deploy/            server-setup.sh（初期設定）、deploy.sh（配置）
├── docs/              この資料、CONTENT_GUIDE.md、OPERATIONS.md、CONTENT_NOTES.md
├── tests/             一連の流れのテスト（pytest）
├── Dockerfile / docker-compose.yml / .env.example
```

- 技術：Python 3.12、FastAPI、Jinja2、SQLite（WAL）、素の JavaScript。外部 CDN・外部通信なし（閉じたネットワークでも動く）
- 方式の選定：CTFd（OSS の CTF 基盤）も検討資料で比較したが、「ユーザIDだけのログイン」「選択式・グリッド・記述の混在」「講師による段階的な公開」「設問を YAML で Git 管理」に合わせるには改造が大きいため、機能を参考にして小さく自作した
- データ：`data/app.db`（すべての回答・開催回・管理者）、`data/secret_key`（Cookie の署名鍵）。バックアップは `data/` だけでよい
- 想定規模：1開催 数十人。uvicorn 1ワーカー＋SQLite で十分（受講者のブラウザは10秒ごと、講師画面は5秒ごとに状態を取得）

### データモデル
| テーブル | 内容 |
|---|---|
| admins | 管理者（パスワードは scrypt） |
| events | 開催回（講座ID のリスト、受付中／終了、提出直後の正誤表示、初期表示、自己登録、お知らせ、保存期限） |
| participants | 受講者ID（開催回ごと。メモ欄あり、氏名は持たない） |
| exercise_states | 開催回×演習の 表示・受付・解答公開・公開したヒント・タイマー開始時刻 |
| answers | 受講者×設問の回答（JSON）と講師の手動判定 |
| review_flags | 要採点の指定を管理画面で変えたもの（講座×演習×設問。行がなければ YAML の review） |
| submissions | 受講者×演習の状態（入力中／提出済）・提出回数・提出時の設問の版 |
| notes | 受講者×演習のメモ（本人だけが読み書き。講師の画面・CSV・集計には出さない。空にすると行を消す。「回答を消去」で一緒に消える） |
| audit_log | 操作記録 |

採点は保存せず表示のたびに YAML の正解で計算する。講座前に正解を直しても、過去の回答の正誤がそのまま直る。

### セキュリティ上の前提
- 組織内ネットワークでの運用が前提（受講者はパスワードなし）。インターネットに公開しない
- HTTP で動かしている。HTTPS が必要になったら前段にリバースプロキシ（Caddy など）を置き、`.env` の `COOKIE_SECURE=1`
- CSRF 対策：Cookie は SameSite=Lax、API は独自ヘッダ必須

## 4. 環境

| 項目 | 内容 |
|---|---|
| サーバ | 172.20.100.39（hostname forms、Ubuntu 26.04、2 vCPU／2GB／28GB） |
| SSH | `ssh -i ~/.ssh/id_ed25519_np ubuntu@172.20.100.39`（sudo 可） |
| 配置先 | `/opt/training-form`（`.env` と `data/` はサーバにだけある） |
| 起動 | Docker Compose（`restart: unless-stopped`、ポート 80） |
| バックアップ | 毎日 3:30 `data/backup/`（30日保持） |
| 配置中のコミット | `/opt/training-form/DEPLOYED` |
| 管理者の初期パスワード | サーバの `/opt/training-form/.env`（初回ログイン後に画面で変更すること） |

### 新しいサーバに作り直す手順（再現）
```sh
git clone https://github.com/haruki-ht/training-form.git && cd training-form
ssh ubuntu@<server> 'sudo sh -s' < deploy/server-setup.sh     # Docker 導入、/opt/training-form、バックアップの cron
DEPLOY_HOST=ubuntu@<server> deploy/deploy.sh                   # GitHub の main を配置して起動
ssh ubuntu@<server> 'vi /opt/training-form/.env && cd /opt/training-form && docker compose up -d'  # ADMIN_PASSWORD を設定
```
データを移す場合は、旧サーバの `data/` を（`docker compose stop` してから）コピーする。

### 手元での開発
```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
ADMIN_PASSWORD=testpass1234 DATA_DIR=./data .venv/bin/uvicorn app.main:app --reload --port 8000
.venv/bin/python -m pytest -q          # テスト
.venv/bin/python -m app.content content # 設問データの検証
```
Docker がある環境なら `cp .env.example .env && docker compose up -d --build` でも動く。

### 変更の反映ルール
- 本番には **GitHub に push 済みのコミットだけ**を出す（`deploy/deploy.sh` は `origin/main` を `git archive` して送るので、手元の未コミットの変更は混ざらない）
- 作業前に `git fetch` して最新を取り込む（複数の環境で作業する前提）

## 5. 設問データ

| 講座 | ファイル | 演習 | 設問（自動採点） |
|---|---|---|---|
| OSINT基礎（現行） | content/osint-basic.yaml | チャレンジ 8・ハンズオン 5 | 49（15） |
| OSINT基礎（改良版） | content/osint-basic-v2.yaml | ミニ演習 8・チャレンジ 8・ハンズオン 7・総合演習 4 | 88（29） |
| OSINT実践 | content/osint-advanced.yaml | チャレンジ 26・ハンズオン 6 | 130（14） |

- スライド（pptx の本文・ノート）と解答例資料から作成。出典の食い違い、未確定の答え、作成時に判断した箇所は **docs/CONTENT_NOTES.md** にまとめた。**講座で使う前に講師の確認が必要**
- 書き方は docs/CONTENT_GUIDE.md。運営手順は docs/OPERATIONS.md
- 新しい解答フォームは管理画面の「設問データ」→「新しい解答フォーム」からも作れる（ひな形・複製・YAML アップロード）
- 受講者向けの使い方 `/help` と操作体験 `/demo`（ログイン不要、体験の入力はブラウザ内だけ）。体験の設問は app/demo/demo.yaml

## 6. 検討資料の未決事項への対応

| 未決事項（検討資料 9章） | 今回の扱い |
|---|---|
| 1. 設置場所 | 組織内のオンプレミス（172.20.100.39）。**受講環境（Host OS のブラウザ）から到達できるかは未確認** |
| 2. 同時利用人数 | 数十人を想定（負荷試験は未実施） |
| 3. 認証 | 受講者＝ユーザIDのみ（依頼どおり）、講師＝ユーザ名＋パスワード |
| 4. 保存期間と削除 | 開催回ごとに保存期限を設定、期限切れを一覧で表示、画面またはコマンドで削除（自動削除はしない） |
| 5. 短文の自動採点 | 答えが1つに決まるものだけ（正規化して完全一致＋別解）。他は講師の手動判定 |
| 6. 実践講座の設問の取り込み | スライドと解答 md から全演習を取り込んだ（未確定の答えあり） |
| 7. 解答例資料の自動生成 | 講師用の解答一覧を画面・印刷（PDF）・Markdown で出力できる |
| 8. Mattermost 連携 | 未実装（受講者画面の「お知らせ」で代替） |

## 7. 未対応・今後の課題

- 受講環境からの到達性の確認（会場・顧客環境のネットワークから 172.20.100.39:80 に届くか）
- CONTENT_NOTES.md の「要確認」「未確定」の解消（特に実践講座 ch5-1・5-2・6-7・7-1・8-2 の答え、改良版 ho5-1 q1）
- スライドのノートに残る Cloudflare 移行前の値の修正（スライド側の作業）
- HTTPS 化（必要になれば）、Mattermost への通知連携、負荷試験
- 設問の改名・削除時の旧回答の扱い（現在は画面に出なくなるだけで DB には残る）
- 受講者の回答の HTML ダウンロードは受講者が自分で行う。講師が一括で配る機能はない（個別には管理画面からダウンロード可）
