# TDengine IDMP Agent Harness

Self-sustaining harness that loops over every IDMP MCP/REST function for **any** configured IDMP instance.

## Runtime

Configured only via environment / `.env`:

- `IDMP_URL` — target instance base URL
- Auth via `IDMP_API_KEY` or `IDMP_USER`+`IDMP_PASSWORD` (or MCP fallback)
- Optional MCP: `IDMP_MCP_CONFIG`, `IDMP_MCP_SERVER`

## Commands

```bash
./run.sh doctor
./run.sh tick
./run.sh daemon
./run.sh coverage
./run.sh status
./run.sh reset
```

## Agent loop contract

Follow `prompts/AGENT_TICK.md` on every wake. Persist progress in `data/state.json`. When switching instances, run `./run.sh reset` first.
