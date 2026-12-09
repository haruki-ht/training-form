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
# 設問データ（content/）は、管理画面で編集されたファイルを上書きしない。
#   .content-base/ に前回配置した GitHub の版を置き、サーバのファイルがそれと違えば「画面で編集済み」とみなす。
#   GitHub の版で上書きするときは FORCE_CONTENT=1（サーバの版は content-backup/日時/ に残す）。
$SSH "set -e; cd $DIR; FORCE_CONTENT=${FORCE_CONTENT:-0}; STAMP=\$(date +%Y%m%d_%H%M%S)
  rm -rf app deploy docs scripts tests
  mkdir -p content .content-base
  kept=''
  for f in \$(cd .incoming/content && find . -type f | sed 's|^\./||'); do
    new=.incoming/content/\$f; cur=content/\$f; base=.content-base/\$f
    mkdir -p \$(dirname \$cur) \$(dirname \$base)
    if [ -f \$cur ] && [ -f \$base ] && ! cmp -s \$cur \$base && ! cmp -s \$cur \$new; then
      if [ \$FORCE_CONTENT = 1 ]; then
        mkdir -p content-backup/\$STAMP/\$(dirname \$f); cp -p \$cur content-backup/\$STAMP/\$f
        cp \$new \$cur; echo \"!! content/\$f：画面で編集された版を content-backup/\$STAMP/ に退避して GitHub の版にしました\"
      else
        kept=\"\$kept \$f\"; continue
      fi
    else
      cp \$new \$cur
    fi
    cp \$new \$base
  done
  rm -rf .incoming/content
  cp -a .incoming/. . && rm -rf .incoming
  # アプリ（uid 10001、グループ CONTENT_GID）が content/ に書き込めるように
  find content -user \$(id -u) -exec chmod g+rwX {} +; find content -type d -user \$(id -u) -exec chmod g+s {} +
  [ -f .env ] || { cp .env.example .env; echo '!! .env を作成しました。ADMIN_PASSWORD を変更してください'; }
  APP_VERSION=$SHA docker compose up -d --build
  echo \"\$(date '+%F %T') $SHA\" >> DEPLOYED
  [ -z \"\$kept\" ] || echo \"!! 画面で編集された設問データはサーバの版を残しました：\$kept
!! 管理画面からダウンロードして GitHub に反映するか、FORCE_CONTENT=1 で GitHub の版にしてください\"
  sleep 3; docker compose ps; curl -fsS http://127.0.0.1:\${HTTP_PORT:-80}/healthz || true; echo"
