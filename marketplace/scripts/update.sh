#!/bin/bash
# Update AdClaw on a DigitalOcean 1-Click Droplet. Run as root:
#   curl -fsSL https://raw.githubusercontent.com/Citedy/adclaw/main/marketplace/scripts/update.sh | bash
#
# Settings and chats stay. Port 8088 closes to the internet; to keep it open,
# run with ADCLAW_BIND=0.0.0.0. To choose a version, end with: bash -s -- 1.0.34-core
set -euo pipefail

if [ "$(id -u)" != 0 ]; then
  echo "Run this as root."
  exit 1
fi
unit=/etc/systemd/system/adclaw.service

if [ ! -f "$unit" ]; then
  echo "This is not a 1-Click Droplet: $unit is missing. Use install.sh instead."
  exit 1
fi

# Names without a variant, such as latest or 1.0.5, are the full image.
variant_of() {
  case "$1" in *core*) echo core ;; *browser*) echo browser ;; *) echo full ;; esac
}
tag="${1:-$(variant_of "$(sed -n -E 's#.*nttylock/adclaw:([^ ]+).*#\1#p' "$unit")")}"
variant="$(variant_of "$tag")"
image="nttylock/adclaw:$tag"
bind="${ADCLAW_BIND:-127.0.0.1}"
if ! [[ "$tag" =~ ^[A-Za-z0-9._-]+$ && "$bind" =~ ^[0-9.]+$ ]]; then
  echo "Use a version such as 1.0.34-core and an address such as 127.0.0.1"
  exit 1
fi

docker pull "$image"

# The old version has no password, so going back to it must not open the port again.
sed -i -E "s#-p ([0-9.]+:)?8088:8088#-p $bind:8088:8088#" "$unit"
# After a failed update the copy is still of the version that worked: keep it.
[ -f "$unit.before-update" ] || cp "$unit" "$unit.before-update"
# The service file names the image, so a pull alone would start the old one.
sed -i -E "s#nttylock/adclaw:[^ ]+#$image#" "$unit"

if [ "$bind" = "127.0.0.1" ] && command -v ufw >/dev/null; then
  ufw delete allow 8088/tcp >/dev/null 2>&1 || true
  ufw route delete allow proto tcp from any to any port 8088 >/dev/null 2>&1 || true
fi

# The greeting of older Droplets names the address that is closed now.
if [ "$bind" = "127.0.0.1" ] && [ -f /etc/update-motd.d/99-one-click ]; then
  sed -i -e 's#443 (HTTPS),$#443 (HTTPS).#' -e '/^  and 8088 (AdClaw Web UI)\.$/d' \
    -e 's#^  In a web browser, open:$#  On your own computer, run: ssh -L 8088:127.0.0.1:8088 root@$myip\n  Password: docker exec adclaw adclaw password\n  Then open in a web browser:#' \
    -e 's#http://\$myip:8088#http://localhost:8088#' /etc/update-motd.d/99-one-click
fi

# Older Droplets have an `adclaw-ctl update` that kept the old version.
if [ -f /usr/local/bin/adclaw-ctl ]; then
  sed -i 's#^    docker pull nttylock/adclaw:latest$#    docker pull nttylock/adclaw:'"$variant"' \&\& sed -i -E "s|nttylock/adclaw:[^ ]+|nttylock/adclaw:'"$variant"'|" /etc/systemd/system/adclaw.service \&\& systemctl daemon-reload#' \
    /usr/local/bin/adclaw-ctl
fi

systemctl daemon-reload
systemctl restart adclaw

echo "Waiting for AdClaw to start..."
for _ in $(seq 1 30); do
  if docker exec adclaw python3 -c "import urllib.request as r; r.urlopen('http://127.0.0.1:8088/api/health', timeout=3)" 2>/dev/null; then
    password="$(docker exec adclaw adclaw password 2>/dev/null || echo "not used, ADCLAW_AUTH is off")"
    echo ""
    mv "$unit.before-update" "$unit.previous"
    echo "AdClaw now runs $image"
    echo "Password: $password"
    if [ "$bind" = "127.0.0.1" ]; then
      echo "To open it, run this on your own computer and keep it running:"
      echo "  ssh -L 8088:127.0.0.1:8088 root@$(hostname -I | awk '{print $1}')"
      echo "Then open http://localhost:8088"
    fi
    exit 0
  fi
  sleep 5
done
echo "AdClaw did not start. See: journalctl -u adclaw -n 50"
echo "To go back: cp $unit.before-update $unit && systemctl daemon-reload && systemctl restart adclaw"
exit 1
