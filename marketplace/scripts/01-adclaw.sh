#!/bin/bash
set -euo pipefail

# AdClaw 1-Click Droplet — install script
# Runs during Packer image build (NOT at first boot)
#
# Pin a versioned Docker tag at snapshot build time — never bake `latest`.
# Marketplace 1-Click is 1 GB–compatible: use core by default.
# Override for a new Marketplace release, e.g.:
#   ADCLAW_IMAGE=nttylock/adclaw:1.0.34-core bash 01-adclaw.sh

ADCLAW_IMAGE="${ADCLAW_IMAGE:-nttylock/adclaw:1.0.34-core}"

echo ">>> Installing AdClaw (${ADCLAW_IMAGE})..."

# Enable and start Docker
systemctl enable docker
systemctl start docker

# Pre-pull the AdClaw image so first boot is fast
docker pull "${ADCLAW_IMAGE}"

# Create persistent volumes
docker volume create adclaw-data
docker volume create adclaw-secret

# Create systemd service for AdClaw
cat > /etc/systemd/system/adclaw.service <<EOF
[Unit]
Description=AdClaw AI Marketing Agent
After=docker.service
Requires=docker.service

[Service]
Type=simple
Restart=always
RestartSec=10
ExecStartPre=-/usr/bin/docker rm -f adclaw
ExecStart=/usr/bin/docker run --rm --name adclaw \\
  -p 127.0.0.1:8088:8088 \\
  -v adclaw-data:/app/working \\
  -v adclaw-secret:/app/working.secret \\
  --env-file /etc/adclaw/env \\
  ${ADCLAW_IMAGE}
ExecStop=/usr/bin/docker stop adclaw

[Install]
WantedBy=multi-user.target
EOF

# Create default env file
mkdir -p /etc/adclaw
cat > /etc/adclaw/env <<'EOF'
ADCLAW_ENABLED_CHANNELS=console,telegram
LOG_LEVEL=INFO
# Uncomment and set your Telegram bot token:
# TELEGRAM_BOT_TOKEN=
# Chat IDs the bot answers, separated by commas:
# TELEGRAM_ALLOWED_CHATS=
# Optional: Citedy API key for MCP tools
# CITEDY_API_KEY=
EOF

# Enable service (will start on first boot)
systemctl daemon-reload
systemctl enable adclaw.service

# Create adclaw helper command
cat > /usr/local/bin/adclaw-ctl <<'SCRIPT'
#!/bin/bash
case "${1:-help}" in
  status)  systemctl status adclaw ;;
  logs)    docker logs -f adclaw ;;
  restart) systemctl restart adclaw ;;
  stop)    systemctl stop adclaw ;;
  start)   systemctl start adclaw ;;
  password) docker exec adclaw adclaw password ;;
  config)  nano /etc/adclaw/env && echo "Run 'adclaw-ctl restart' to apply changes." ;;
  update)
    # The service file names the image, so a pull alone would start the old one.
    unit=/etc/systemd/system/adclaw.service
    # Names without a variant, such as latest or 1.0.5, are the full image.
    case "$(grep -oE 'nttylock/adclaw:[^ ]+' "$unit")" in
      *core*) variant=core ;; *browser*) variant=browser ;; *) variant=full ;;
    esac
    image="nttylock/adclaw:${2:-$variant}"
    [[ "$image" =~ ^nttylock/adclaw:[A-Za-z0-9._-]+$ ]] && docker pull "$image" || exit 1
    sed -i -E "s#nttylock/adclaw:[^ ]+#$image#" "$unit"
    systemctl daemon-reload
    systemctl restart adclaw
    echo "AdClaw now runs $image"
    ;;
  help|*)
    echo "Usage: adclaw-ctl {status|logs|restart|stop|start|password|config|update}"
    echo ""
    echo "  status   — show service status"
    echo "  logs     — stream container logs"
    echo "  restart  — restart AdClaw"
    echo "  stop     — stop AdClaw"
    echo "  start    — start AdClaw"
    echo "  password — show the web console password"
    echo "  config   — edit environment config"
    echo "  update   — install the newest version, or the one you name: update 1.0.34-core"
    ;;
esac
SCRIPT
chmod +x /usr/local/bin/adclaw-ctl

echo ">>> AdClaw installed successfully (${ADCLAW_IMAGE})."
