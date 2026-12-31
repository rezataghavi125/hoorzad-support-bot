#!/usr/bin/env bash
# Run on an Ubuntu/Debian server as root (or with sudo).
# Sets up the bot as a systemd service that restarts automatically.
set -euo pipefail

APP_DIR=/opt/sanyarcobot
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "==> Installing Python + venv"
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 python3-venv python3-pip curl

echo "==> Creating service user"
id -u sanyarbot >/dev/null 2>&1 || useradd --system --create-home --shell /usr/sbin/nologin sanyarbot

echo "==> Copying files to $APP_DIR"
mkdir -p "$APP_DIR"
cp "$SRC_DIR/bot.py" "$APP_DIR/bot.py"
cp "$SRC_DIR/requirements.txt" "$APP_DIR/requirements.txt"
cp "$SRC_DIR/.env" "$APP_DIR/.env"
cp "$SRC_DIR/deploy/sanyarcobot.service" /etc/systemd/system/sanyarcobot.service

echo "==> Creating virtualenv and installing requirements"
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/.venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt"

echo "==> Setting permissions"
chown -R sanyarbot:sanyarbot "$APP_DIR"
chmod 600 "$APP_DIR/.env"
chmod 644 /etc/systemd/system/sanyarcobot.service

echo "==> Enabling and starting service"
systemctl daemon-reload
systemctl enable --now sanyarcobot

echo "==> Status"
systemctl --no-pager status sanyarcobot || true
echo "==> Logs (last 20 lines)"
journalctl -u sanyarcobot -n 20 --no-pager || true
echo "DONE"
