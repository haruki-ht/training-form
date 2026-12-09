# training-form（トレーニング解答フォーム）

研修の演習（ミニ演習・チャレンジ・ハンズオン・総合演習）の回答を受け付け、講師が進捗と傾向を見ながら進行するための Web アプリ。
設問は `content/*.yaml`（1ファイル＝1講座）が唯一の元データ。現在の講座：OSINT基礎、OSINT基礎（改良版）、OSINT実践。

- 受講者：ユーザIDだけでログイン → 講座・演習の種類を切り替えて回答（自動保存）→ 演習ごとに提出 → 最後に自分の解答を HTML で保存
- 講師・管理者：開催回の作成、受講者IDの登録、進捗ボード、演習の公開／締切／解答公開／ヒント公開、回答分布・正答率、CSV 出力

## すぐ動かす

```sh
cp .env.example .env        # ADMIN_PASSWORD を設定
docker compose up -d --build
# 受講者 http://localhost/ 、管理者 http://localhost/admin
```

Docker なしの場合：

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
ADMIN_PASSWORD=testpass1234 .venv/bin/uvicorn app.main:app --port 8000
.venv/bin/python -m pytest -q
```

## 資料

| 資料 | 内容 |
|---|---|
| [docs/HANDOFF.md](docs/HANDOFF.md) | 引継資料（要件と対応、構成、環境、再構築手順、未対応事項） |
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | 運営手順（講座の前・当日・後、サーバの運用） |
| [docs/CONTENT_GUIDE.md](docs/CONTENT_GUIDE.md) | 設問 YAML の書き方、他のトレーニングの追加方法 |
| [docs/CONTENT_NOTES.md](docs/CONTENT_NOTES.md) | 各講座の設問の出典と、講座前に確認が必要な事項 |

## 配置

```sh
ssh ubuntu@<server> 'sudo sh -s' < deploy/server-setup.sh   # 初回のみ
deploy/deploy.sh                                             # GitHub の origin/main を配置
```
