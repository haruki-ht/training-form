#!/bin/sh
# GitHub に push 済みのコミットをサーバへ配置して起動する（手元の未コミットの変更は混ざらない）。
#   deploy/deploy.sh [ref]          既定は origin/main
# 環境変数：DEPLOY_HOST（既定 ubuntu@172.20.100.39）、SSH_KEY（既定 ~/.ssh/id_ed25519_np）
set -eu
cd "$(dirname "$0")/.."
HOST=${DEPLOY_HOST:-ubuntu@172.20.100.39}
KEY=${SSH_KEY:-$HOME/.ssh/id_ed25519_np}
DIR=/opt/training-form
git fetch -q origin
REF=${1:-origin/main}
SHA=$(git rev-parse --short "$REF")
echo "deploy $REF ($SHA) -> $HOST:$DIR"
SSH="ssh -i $KEY $HOST"
# アプリ本体と設問データを差し替える（data/ と .env はサーバ側に残る）
$SSH "mkdir -p $DIR/.incoming && rm -rf $DIR/.incoming/*"
git archive "$SHA" | $SSH "tar -x -C $DIR/.incoming"
$SSH "set -e; cd $DIR
  rm -rf app content deploy docs scripts tests
  cp -a .incoming/. . && rm -rf .incoming
  [ -f .env ] || { cp .env.example .env; echo '!! .env を作成しました。ADMIN_PASSWORD を変更してください'; }
  APP_VERSION=$SHA docker compose up -d --build
  echo \"\$(date '+%F %T') $SHA\" >> DEPLOYED
  sleep 3; docker compose ps; curl -fsS http://127.0.0.1:\${HTTP_PORT:-80}/healthz || true; echo"
