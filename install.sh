#!/usr/bin/env bash
set -euo pipefail

# AdClaw — AI Marketing Assistant
# Quick install: curl -sSL https://raw.githubusercontent.com/Citedy/adclaw/main/install.sh | bash

ADCLAW_IMAGE="${ADCLAW_IMAGE:-nttylock/adclaw:latest}"
ADCLAW_PORT="${ADCLAW_PORT:-}"
ADCLAW_BIND="${ADCLAW_BIND:-}"

echo "============================================"
echo "  AdClaw — AI Marketing Assistant Installer"
echo "============================================"
echo ""

# Check Docker
if ! command -v docker &>/dev/null; then
  echo "Docker is not installed. Installing Docker..."
  curl -fsSL https://get.docker.com | sh
  echo "Docker installed."
fi

# Check Docker running
if ! docker info &>/dev/null; then
  echo "ERROR: Docker daemon is not running. Please start Docker and retry."
  exit 1
fi

# Prompt for Citedy API key
echo ""
echo "Get your free Citedy API key at: https://www.citedy.com/developer"
read -rp "Citedy API key (or press Enter to skip): " CITEDY_API_KEY

# Prompt for Telegram bot token
echo ""
echo "Create a Telegram bot via @BotFather to chat with AdClaw from your phone."
read -rp "Telegram bot token (or press Enter to skip): " TELEGRAM_BOT_TOKEN

# Keep an existing installation reachable the way it was; a new one opens only here.
if [ -z "$ADCLAW_BIND" ]; then
  OLD_BIND="$(docker inspect -f '{{range index .HostConfig.PortBindings "8088/tcp"}}[{{.HostIp}}]{{end}}' adclaw 2>/dev/null || true)"
  case "$OLD_BIND" in
    "") ADCLAW_BIND="127.0.0.1" ;;
    "[]"*) ADCLAW_BIND="0.0.0.0" ;;
    *) ADCLAW_BIND="${OLD_BIND%%]*}"; ADCLAW_BIND="${ADCLAW_BIND#[}" ;;
  esac
fi

if [ -z "$ADCLAW_PORT" ]; then
  ADCLAW_PORT="$(docker inspect -f '{{range index .HostConfig.PortBindings "8088/tcp"}}{{.HostPort}} {{end}}' adclaw 2>/dev/null || true)"
  ADCLAW_PORT="${ADCLAW_PORT%% *}"
  ADCLAW_PORT="${ADCLAW_PORT:-8088}"
fi

# A password you chose stays too.
if [ -z "${ADCLAW_PASSWORD:-}" ]; then
  ADCLAW_PASSWORD="$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' adclaw 2>/dev/null \
    | sed -n 's/^ADCLAW_PASSWORD=//p' || true)"
fi

# Pull latest image
echo ""
echo "Pulling $ADCLAW_IMAGE ..."
docker pull "$ADCLAW_IMAGE"

# Stop existing container if present
if docker container inspect adclaw >/dev/null 2>&1; then
  echo ""
  # Older installations kept the saved keys inside the container: copy them out first.
  # If that fails, the script stops here and the old version keeps running.
  if ! docker inspect -f '{{range .Mounts}}{{.Destination}} {{end}}' adclaw | grep -q '/app/working.secret '; then
    echo "Keeping your saved keys..."
    if PROBLEM="$(docker cp adclaw:/app/working.secret/. - 2>&1 >/dev/null)"; then
      docker cp adclaw:/app/working.secret/. - \
        | docker run --rm -i --entrypoint sh -v adclaw-secret:/keys "$ADCLAW_IMAGE" -c 'tar -x -C /keys' \
        || { echo "ERROR: could not copy your saved keys. Your old version is still running."; exit 1; }
    elif [[ "$PROBLEM" != *"Could not find the file"* ]]; then
      echo "ERROR: could not read your saved keys: $PROBLEM"
      echo "Nothing was changed."
      exit 1
    fi
  fi
  echo "Stopping existing AdClaw container..."
  docker stop adclaw >/dev/null
  docker rm adclaw >/dev/null
fi

# Build run command
RUN_ARGS=(
  -d
  --name adclaw
  --restart unless-stopped
  -p "${ADCLAW_BIND}:${ADCLAW_PORT}:8088"
  -v adclaw-data:/app/working
  -v adclaw-secret:/app/working.secret
  -e "ADCLAW_ENABLED_CHANNELS=discord,dingtalk,feishu,qq,console,telegram"
  -e "LOG_LEVEL=INFO"
)

[ -n "${CITEDY_API_KEY:-}" ] && RUN_ARGS+=(-e "CITEDY_API_KEY=$CITEDY_API_KEY")
[ -n "${TELEGRAM_BOT_TOKEN:-}" ] && RUN_ARGS+=(-e "TELEGRAM_BOT_TOKEN=$TELEGRAM_BOT_TOKEN")
[ -n "${TELEGRAM_ALLOWED_CHATS:-}" ] && RUN_ARGS+=(-e "TELEGRAM_ALLOWED_CHATS=$TELEGRAM_ALLOWED_CHATS")
[ -n "${ADCLAW_PASSWORD:-}" ] && RUN_ARGS+=(-e "ADCLAW_PASSWORD=$ADCLAW_PASSWORD")

echo ""
echo "Starting AdClaw..."
docker run "${RUN_ARGS[@]}" "$ADCLAW_IMAGE"

echo ""
echo "============================================"
echo "  AdClaw is running!"
echo ""
echo "  Web UI:   http://localhost:${ADCLAW_PORT}"
echo "  Password: docker exec adclaw adclaw password"
if [ -n "${TELEGRAM_BOT_TOKEN:-}" ] && [ -z "${TELEGRAM_ALLOWED_CHATS:-}" ]; then
echo "  Telegram: write to your bot, then add the chat ID it shows"
echo "            in Channels > Telegram > Allowed chats"
fi
if [ "$ADCLAW_BIND" != "127.0.0.1" ]; then
echo ""
echo "  Port ${ADCLAW_PORT} is open to other computers, as before."
echo "  To close it: ADCLAW_BIND=127.0.0.1 and run this script again."
fi
echo ""
echo "  Manage:   docker logs -f adclaw"
echo "  Stop:     docker stop adclaw"
echo "  Update:   run this script again. Settings, chats and keys stay."
echo "============================================"
