# MCP integration

KasFlex provides an **optional** Model Context Protocol (MCP) integration for
hackathons and external agent frameworks. It is an adapter over the existing
KasFlex APIs, not a second simulator and not a dependency of the core package.

Install the extra:

```bash
pip install -e ".[mcp]"
```

Start the stdio server:

```bash
kasflex mcp
```

Available tools:

| Tool | Purpose |
|---|---|
| `get_day_context` | Price, weather, grid limits and provenance before planning (accepts optional `scenario_id`) |
| `plan_day` | Collaborative checked 24-hour plan with grower policy, optional `scenario_id`, per-hour `import_caps`, commercial position, and crop DLI bounds (`dli_target_mol_m2`, `dli_min_mol_m2`) |
| `verify_saved_plan` | Re-check a human/agent edit against the frozen scenario that produced the run |
| `run_experiment` | Execute a reproducible planner/checker matrix and return summary + CSV |

### Scenarios and per-hour import caps

- Passing a non-empty `scenario_id` to `get_day_context` or `plan_day` automatically selects `data_source="scenario"` and loads that scenario (built-in or saved under `KASFLEX_HOME`).
- Passing `import_caps` to `plan_day` — a JSON object mapping string hour keys (`"0"`..`"23"`) to finite kW limits in `(0, 50000]`, e.g. `{"16": 1500, "17": 1500}` — validates every entry strictly (invalid hours, non-finite numbers, or out-of-range kW raise `ValueError`) and forwards the caps into the grower policy so both the planner and the safety checker enforce them.
- `plan_day` includes `dli_target_mol_m2` and `dli_min_mol_m2` (target minus tolerance) in its response so MCP clients do not need to hard-code crop light bounds.

## Safety boundary

MCP does not bypass the KasFlex checker. An edited plan is still re-verified through
the same saved-run revision/hash mechanism used by the browser. The server is a
research integration surface only; it does not connect to greenhouse equipment,
SCADA, trading systems or live control.

## PowerAgent relationship

PowerAgent/PowerMCP is used as an architectural **pattern**, not as a dependency.
KasFlex owns its greenhouse-specific tools and keeps the agent protocol outside the
simulation internals. Check licences before reusing third-party code.
