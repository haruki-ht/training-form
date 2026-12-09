#!/bin/sh
# 新しい Ubuntu サーバの初期設定（1回だけ）：Docker の導入、配置先と日次バックアップの用意
#   ssh ubuntu@<server> 'sudo sh -s' < deploy/server-setup.sh
set -eu
DIR=/opt/training-form
export DEBIAN_FRONTEND=noninteractive
if ! command -v docker >/dev/null; then
  apt-get update -qq
  apt-get install -y -qq docker.io docker-compose-v2
  systemctl enable --now docker
fi
[ -n "${SUDO_USER:-}" ] && usermod -aG docker "$SUDO_USER" || true
timedatectl set-timezone Asia/Tokyo || true
mkdir -p "$DIR/data/backup"
chown -R 10001:10001 "$DIR/data"   # コンテナ内のユーザ app (uid 10001)
[ -n "${SUDO_USER:-}" ] && chown "$SUDO_USER" "$DIR" || true

# 毎日 3:30 に DB をバックアップし、30日より古いものを消す
cat > /etc/cron.d/training-form-backup <<CRON
30 3 * * * root cd $DIR && docker compose exec -T app python -m app.manage backup >/dev/null 2>&1; find $DIR/data/backup -name 'app-*.db' -mtime +30 -delete
CRON
echo "setup done: $DIR"
