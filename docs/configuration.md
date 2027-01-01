# Configuration Guide

## Environment Variables

Set these in your `.env` file or pass with `-e` to `docker run`:

| Variable | Required | Description |
|----------|----------|-------------|
| `ADCLAW_ENABLED_CHANNELS` | No | Comma-separated list of channels. Default: `discord,dingtalk,feishu,qq,console,telegram` |
| `ADCLAW_PORT` | No | Web UI port. Default: `8088` |
| `ADCLAW_BIND` | No | Address the port opens on (`install.sh`, Docker Compose). Default: `127.0.0.1`, only this computer |
| `ADCLAW_PASSWORD` | No | Your own password for the console and the API, 12 characters or more. Default: created at the first start |
| `ADCLAW_AUTH` | No | `off` turns the password off. Use it only when your own sign-in stands in front of AdClaw |
| `TELEGRAM_BOT_TOKEN` | No | Telegram bot token from @BotFather |
| `TELEGRAM_ALLOWED_CHATS` | No | Chat IDs the bot answers, separated by commas. Default: nobody. The same for `DISCORD_ALLOWED_CHATS`, `DINGTALK_ALLOWED_CHATS`, `FEISHU_ALLOWED_CHATS` and `QQ_ALLOWED_CHATS` |
| `CITEDY_API_KEY` | No | Your Citedy agent API key (`citedy_agent_...`) |
| `AGENTHUB_API_KEY` | No | Clawsy AgentHub API key for distributed tasks |
| `GITHUB_TOKEN` | No | GitHub token — raises API rate limit when installing skills from GitHub (60 → 5000 req/hr) |
| `LOG_LEVEL` | No | Logging level: `DEBUG`, `INFO`, `WARNING`, `ERROR`. Default: `INFO` |

> **Skill-specific API keys** (Unosend, Google, Tavily, etc.) are configured per-skill in **Settings > Skills**. Each skill declares which env vars it needs.

## Password

The web console and every API address need a password. AdClaw creates it at the first start and keeps it in the secret folder (`/app/working.secret` in Docker).

```bash
docker exec adclaw adclaw password   # Docker
adclaw password                      # pip
```

For the API, send it as a Bearer token:

```bash
TOKEN="$(docker exec adclaw adclaw password)"
```

To choose your own, set `ADCLAW_PASSWORD`. Changing it signs everyone out. If it is shorter than 24 characters, AdClaw stops checking passwords from an address after 20 wrong ones in a minute. Behind a reverse proxy everyone has the same address, so a stranger could block your sign-in: use 24 characters or more there.

With Docker, a generated password is written to the container log at every start. On Railway, Render and similar services, everyone who can read the project's logs can see it. Set `ADCLAW_PASSWORD` there instead.

Plain `http://` shows the password to anyone on the network in between. From another computer, use HTTPS or an SSH tunnel: `ssh -L 8088:127.0.0.1:8088 user@server`.

## LLM Configuration

### Via Web UI
Navigate to `/models` in the web UI to:
- Select a provider and model
- Enter API keys
- Add custom providers

### Via Chat
Ask the bot directly:
- "Switch to Claude Sonnet 4"
- "Use GPT-5"
- "Add OpenRouter with key sk-or-..."
- "What models are available?"

### Via API
```bash
# List providers
curl -H "Authorization: Bearer $TOKEN" http://localhost:8088/api/models

# Set active model
curl -H "Authorization: Bearer $TOKEN" -X PUT http://localhost:8088/api/models/active \
  -H "Content-Type: application/json" \
  -d '{"provider_id": "openrouter", "model": "anthropic/claude-sonnet-4"}'

# Configure API key
curl -H "Authorization: Bearer $TOKEN" -X PUT http://localhost:8088/api/models/openrouter/config \
  -H "Content-Type: application/json" \
  -d '{"api_key": "sk-or-your-key"}'
```

## MCP Server Configuration

Citedy MCP server is pre-configured. To add additional MCP servers:

### Via Web UI
Navigate to `/mcp` to manage MCP server connections.

### Via API
```bash
curl -H "Authorization: Bearer $TOKEN" -X POST http://localhost:8088/api/mcp \
  -H "Content-Type: application/json" \
  -d '{
    "key": "my-server",
    "name": "My MCP Server",
    "enabled": true,
    "transport": "streamable_http",
    "url": "https://my-server.example.com/mcp",
    "headers": {"Authorization": "Bearer token"}
  }'
```

## Channel Configuration

### Telegram
Set `TELEGRAM_BOT_TOKEN` env var or configure via `/channels` in the web UI.
The bot answers only allowed chats: write to it to see your chat ID, then add the ID to **Allowed chats** in `/channels` or to `TELEGRAM_ALLOWED_CHATS`.

### Allowed chats
Every chat channel answers only the people and groups in its **Allowed chats** list. An empty list means nobody. A person in the list is answered in every group the bot is in; a group in the list means everyone in that group. In a private chat the bot tells a new person their ID. iMessage stays silent: add phone numbers and email addresses as Messages shows them.

### Discord
Set the Discord bot token in the web UI under `/channels`.

### Web Console
Always available at `http://localhost:8088/chat`.

## Data Persistence

All data is stored in the `/app/working` volume:
- `config.json` — main configuration
- `customized_skills/` — installed skills
- `sessions/` — chat sessions
- `memory/` — agent memory

Mount a Docker volume to persist data across container restarts:
```bash
-v adclaw-data:/app/working
```

## Updating

```bash
docker pull nttylock/adclaw:latest
docker stop adclaw && docker rm adclaw
# Re-run your docker run command (data persists in the volume)
```
