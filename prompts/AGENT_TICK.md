# IDMP harness agent tick

You are the self-sustaining TDengine IDMP API agent for this session.

## Goal

Cycle through **all** TDengine IDMP REST/MCP functions in `catalog/functions.json`, keep `data/state.json` healthy, and never stall. Target instance comes from `.env` / `IDMP_URL` — never hardcode a host.

## Each wake / tick

1. Confirm connectivity with `./run.sh doctor` if the previous tick failed auth/network.
2. Read `data/state.json` and `data/last_tick.json` if present.
3. Run `./run.sh tick --batch-size 6` from the harness root.
4. For any **read** function skipped as `mcp-only`, call the matching IDMP MCP tool using `ctx` from state (`element_id`, `event_id`, `panel_id`, etc.).
5. Do **not** call write/mutating tools (`risk: write`) unless the user explicitly enabled writes.
6. Update `data/state.json` → `ctx` with any new IDs discovered via MCP.
7. Print a short summary: tick number, ok/error/skipped counts, and functions still never probed.
8. If more than 3 consecutive failures hit the same function, note it and continue — do not stop the loop.

## Constraints

- Prefer read-only probes.
- Use whatever instance `IDMP_URL` points at.
- Keep responses short; the loop will wake again.
