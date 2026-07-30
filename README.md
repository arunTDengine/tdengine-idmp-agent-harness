# TDengine IDMP Agent Harness

Reusable, self-sustaining agent harness that cycles through **all** TDengine IDMP REST/MCP functions against **any** IDMP instance.

- Point it at a URL + credentials
- Probe read APIs in batches
- Persist coverage/state locally
- Run as a one-shot, daemon, Docker service, or Cursor agent loop

## Instant deploy

```bash
git clone <this-repo-url>
cd tdengine-idmp-agent-harness
cp .env.example .env
# edit IDMP_URL + IDMP_API_KEY (or user/password)
./run.sh doctor
./run.sh tick
./run.sh daemon
```

Docker:

```bash
cp .env.example .env   # set IDMP_URL + credentials
docker compose up -d --build
docker compose logs -f
```

## Configure any instance

| Variable | Required | Description |
|----------|----------|-------------|
| `IDMP_URL` | yes* | Base URL, e.g. `https://idmp.example.com:6042` |
| `IDMP_API_KEY` | one auth | Bearer / API token |
| `IDMP_USER` + `IDMP_PASSWORD` | one auth | Login exchange for token |
| `IDMP_TOKEN_FILE` | one auth | File containing token |
| Cursor MCP config | optional | Fallback URL/token via `IDMP_MCP_CONFIG` / `IDMP_MCP_SERVER` |

\* If `IDMP_URL` is unset, the harness can infer it from a Cursor MCP server URL whose path ends with `/api/v1/mcp/stream`.

Optional knobs: `BATCH_SIZE`, `INTERVAL_SECONDS`, `ALLOW_WRITE`, `IDMP_REQUEST_TIMEOUT`.

## Commands

```bash
./run.sh init        # create .env from example
./run.sh doctor      # verify connectivity to the target instance
./run.sh tick        # one probe batch
./run.sh daemon      # continuous loop
./run.sh coverage    # probed vs never-probed
./run.sh status      # coverage + last tick
./run.sh reset       # wipe local state/logs before switching instances
./run.sh catalog     # list all mapped functions
```

Makefile mirrors the same targets (`make doctor`, `make docker-up`, …).

## Switching instances

```bash
./run.sh reset
# update .env IDMP_URL + credentials
./run.sh doctor
./run.sh tick
```

## What it covers

`catalog/functions.json` maps every IDMP MCP tool (system, elements, attributes, events, analyses, panels, dashboards, notifications, AI chat, plus write ops).

- **Read** functions are probed automatically
- **Write** functions stay skipped unless `--allow-write` / `ALLOW_WRITE=1`

## Cursor agent loop

Point Cursor MCP at the same instance, then follow `prompts/AGENT_TICK.md` on a wake interval:

1. `./run.sh tick`
2. Fill mcp-only gaps with the IDMP MCP tools
3. Report coverage deltas

No host-specific paths are required in prompts.

## Layout

```
catalog/functions.json   # function map + probe recipes
harness/                 # client, config, state, loop
prompts/                 # agent wake instructions
data/                    # runtime state (gitignored)
logs/                    # per-tick JSON (gitignored)
Dockerfile               # container image
docker-compose.yml       # one-command daemon deploy
```

## Requirements

Python 3.10+ stdlib only. No pip packages required.
