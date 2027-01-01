# Deploying AdClaw on DigitalOcean

This guide covers the user-facing DigitalOcean path for AdClaw.

## One-click deploy

1. Open the DigitalOcean Marketplace listing for AdClaw.
2. Create a Droplet from the **AdClaw** 1-click image.
3. Pick at least:
   - `1 vCPU`
   - `2 GB RAM`
   - `25 GB disk`
4. Wait for the Droplet to finish first boot.

## First login

The console opens only from the Droplet itself. Run this on your own computer and keep it running:

```bash
ssh -L 8088:127.0.0.1:8088 root@<your-droplet-ip>
```

Then open http://localhost:8088 and enter the password. To see the password, run on the Droplet:

```bash
docker exec adclaw adclaw password
```

If `adclaw` has no `password` command, the Droplet runs a version before 1.0.34, which anyone can open without a password. Update it now, see [Updates](#updates).

## First-run setup

In the welcome wizard:

1. choose your LLM provider
2. paste the provider API key
3. optionally connect Telegram or other channels
4. start using the web console

## SSH management

You can also manage the Droplet over SSH:

```bash
ssh root@<your-droplet-ip>
```

Available helper commands:

```bash
adclaw-ctl status
adclaw-ctl logs
adclaw-ctl config
adclaw-ctl update
adclaw-ctl restart
```

## Configuration

- Main environment file: `/etc/adclaw/env`
- AdClaw web UI: http://localhost:8088 through the SSH command above

To connect Telegram later:

1. add `TELEGRAM_BOT_TOKEN` to `/etc/adclaw/env`
2. run `adclaw-ctl restart`
3. write to your bot and add the chat ID it shows in **Channels > Telegram > Allowed chats**

## Updates

To pull the latest shipped image and restart AdClaw:

```bash
adclaw-ctl update
```

On a Droplet created before version 1.0.34, run this once as root instead. It keeps your settings and chats, closes port `8088` to the internet and repairs `adclaw-ctl update`:

```bash
curl -fsSL https://raw.githubusercontent.com/Citedy/adclaw/main/marketplace/scripts/update.sh | bash
```

## What this deploy includes

- Ubuntu 24.04 LTS
- Docker-based AdClaw runtime
- `adclaw-ctl` helper
- firewall defaults for SSH, HTTP and HTTPS

## Related docs

- [`docs/getting-started.md`](../getting-started.md)
- [`docs/personas.md`](../personas.md)
- [`marketplace/README.md`](../../marketplace/README.md)
