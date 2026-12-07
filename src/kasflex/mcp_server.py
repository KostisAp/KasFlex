"""Optional Model Context Protocol server for KasFlex.

This is an integration surface, not a new dependency of the core. Install the
optional mcp extra when an agent framework needs to drive KasFlex. The tools call
the same UiServer methods as the browser, so MCP clients cannot bypass verification
or create a second implementation of the simulator.
"""

from __future__ import annotations

import math
from typing import Any

from mcp.server import MCPServer
from pydantic import StrictFloat

from kasflex.resources import default_config_path
from kasflex.ui.server import UiServer

_MAX_IMPORT_CAP_KW = 50_000.0

mcp = MCPServer(
    "KasFlex",
    instructions=(
        "Greenhouse energy-planning simulator. Simulation only; greenhouse outputs "
        "are not validated for operational control. Prefer get_day_context before "
        "plan_day, and verify_saved_plan after any human/agent edit."
    ),
)


def _ui() -> UiServer:
    return UiServer(config_path=str(default_config_path()), anonymous=True)


def _validate_import_caps(raw: dict[str, float] | None) -> dict[int, float]:
    """Validate JSON-keyed hourly import caps before handing them to the planner.

    ``clean_import_caps`` in the UI silently drops malformed entries; MCP callers
    need an explicit error so invalid tool arguments never disappear unnoticed.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("import_caps must be a mapping of hour (0-23) to kW")
    caps: dict[int, float] = {}
    for raw_hour, raw_kw in raw.items():
        if isinstance(raw_hour, bool):
            raise ValueError(f"import_caps hour must be an integer 0-23, got {raw_hour!r}")
        if isinstance(raw_hour, int):
            hour = raw_hour
        elif isinstance(raw_hour, str) and raw_hour.isascii() and raw_hour.isdigit():
            hour = int(raw_hour)
            if str(hour) != raw_hour:
                raise ValueError(
                    f"import_caps hour must be a canonical integer 0-23, got {raw_hour!r}"
                )
        else:
            raise ValueError(f"import_caps hour must be an integer 0-23, got {raw_hour!r}")
        if not 0 <= hour <= 23:
            raise ValueError(f"import_caps hour must be between 0 and 23, got {hour}")
        if hour in caps:
            raise ValueError(f"duplicate import_caps entry for hour {hour}")

        if isinstance(raw_kw, bool):
            raise ValueError(
                f"import_caps kW for hour {hour} must be finite and in (0, 50000], got {raw_kw!r}"
            )
        try:
            kw = float(raw_kw)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"import_caps kW for hour {hour} must be finite and in (0, 50000], got {raw_kw!r}"
            ) from exc
        if not math.isfinite(kw) or not (0.0 < kw <= _MAX_IMPORT_CAP_KW):
            raise ValueError(
                f"import_caps kW for hour {hour} must be finite and in (0, 50000], got {raw_kw!r}"
            )
        caps[hour] = kw
    return caps


@mcp.tool()
def get_day_context(
    data_source: str = "synthetic",
    date: str = "",
    scenario_id: str = "",
) -> dict[str, Any]:
    """Return price, weather, grid limits and provenance for one planning day."""
    overrides: dict[str, Any] = {"data_source": "scenario" if scenario_id else data_source}
    if scenario_id:
        overrides["scenario_id"] = scenario_id
    if date:
        overrides["date"] = date
    return _ui().day_context(overrides)


@mcp.tool()
def plan_day(
    priority: str = "balanced",
    data_source: str = "synthetic",
    date: str = "",
    battery_reserve_pct: float = 45.0,
    avoid_chp_night: bool = False,
    prefer_stored_heat: bool = True,
    brief: str = "",
    scenario_id: str = "",
    import_caps: dict[str, StrictFloat] | None = None,
) -> dict[str, Any]:
    """Create a checked 24-hour collaborative plan and its commercial position."""
    caps = _validate_import_caps(import_caps)
    overrides: dict[str, Any] = {
        "planner": "collaborative",
        "data_source": "scenario" if scenario_id else data_source,
    }
    if scenario_id:
        overrides["scenario_id"] = scenario_id
    if date:
        overrides["date"] = date
    ui = _ui()
    result = ui.run(
        overrides,
        policy={
            "priority": priority,
            "battery_reserve_pct": battery_reserve_pct,
            "avoid_chp_night": avoid_chp_night,
            "prefer_stored_heat": prefer_stored_heat,
            "brief": brief,
            "import_caps": caps,
        },
    )
    crop = ui.base.hub.crop
    dli_target = float(result.get("crop_target_mol_m2", crop.dli_target_mol_m2))
    result["dli_target_mol_m2"] = dli_target
    result["dli_min_mol_m2"] = dli_target - float(crop.dli_tolerance_mol_m2)
    return result


@mcp.tool()
def verify_saved_plan(
    run_id: str,
    revision: int,
    plan_hash: str,
    plan: list[dict[str, Any]],
) -> dict[str, Any]:
    """Re-check an edited plan against the frozen scenario that produced it."""
    return _ui().verify(
        {},
        plan,
        reference={"run_id": run_id, "revision": revision, "plan_hash": plan_hash},
    )


@mcp.tool()
def run_experiment(
    days: int = 3,
    planners: list[str] | None = None,
    verified: bool = True,
    unverified: bool = False,
    feedback: bool = True,
) -> dict[str, Any]:
    """Run a reproducible experiment matrix and return its summary plus CSV."""
    modes = []
    if verified:
        modes.append("verified")
    if unverified:
        modes.append("unverified")
    return _ui().run_experiment_batch(
        {
            "days": days,
            "planners": planners or ["collaborative", "rule-based"],
            "checker_modes": modes or ["verified"],
            "feedback": feedback,
        }
    )


if __name__ == "__main__":
    mcp.run()
