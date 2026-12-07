"""MCP server tools for scenario selection, per-hour import caps and DLI bounds."""

from __future__ import annotations

import pytest

pytest.importorskip("mcp")

from kasflex.config import ScenarioConfig
from kasflex.mcp_server import get_day_context, plan_day
from kasflex.resources import default_config_path


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Keep MCP tool runs out of the repository's results directory."""
    monkeypatch.setenv("KASFLEX_HOME", str(tmp_path))


def test_get_day_context_with_scenario_id_selects_scenario():
    context = get_day_context(scenario_id="grid-notice")
    assert context["data_source"] == "scenario"
    assert context["date"] == "2023-01-31"
    assert context["scenario"] is not None
    assert context["scenario"]["id"] == "grid-notice"


def test_plan_day_with_scenario_and_caps_respects_caps():
    uncapped = plan_day(scenario_id="grid-notice", prefer_stored_heat=False)
    assert uncapped["data_source"] == "scenario"
    assert uncapped["scenario"]["id"] == "grid-notice"
    evening_uncapped = [row for row in uncapped["plan"] if row["hour"] in {16, 17, 18, 19}]
    assert any(row["grid_import_kw"] > 1500.0 for row in evening_uncapped)

    caps = {"16": 1500.0, "17": 1500.0, "18": 1500.0, "19": 1500.0}
    capped = plan_day(
        scenario_id="grid-notice",
        prefer_stored_heat=False,
        import_caps=caps,
    )
    assert capped["accepted"] is True
    assert capped["data_source"] == "scenario"
    assert capped["scenario"]["id"] == "grid-notice"
    assert capped["policy"]["import_caps"] == {16: 1500.0, 17: 1500.0, 18: 1500.0, 19: 1500.0}
    for row in capped["plan"]:
        if row["hour"] in {16, 17, 18, 19}:
            assert row["import_limit_kw"] == pytest.approx(1500.0)
            assert row["grid_import_kw"] <= 1500.0 + 1e-6


@pytest.mark.parametrize(
    "bad_caps",
    [
        {"24": 1500.0},
        {"-1": 1500.0},
        {"evening": 1500.0},
        {"16": 0.0},
        {"16": -100.0},
        {"16": 60_000.0},
        {"16": float("nan")},
        {"16": float("inf")},
        {"16": float("-inf")},
        {"16": True},
    ],
)
def test_plan_day_rejects_bad_caps(bad_caps):
    with pytest.raises(ValueError):
        plan_day(scenario_id="grid-notice", prefer_stored_heat=False, import_caps=bad_caps)


def test_plan_day_reports_dli_bounds():
    result = plan_day(scenario_id="grid-notice", prefer_stored_heat=False)
    crop = ScenarioConfig.from_yaml(default_config_path()).hub.crop
    assert result["dli_target_mol_m2"] == pytest.approx(crop.dli_target_mol_m2)
    assert result["dli_min_mol_m2"] == pytest.approx(
        crop.dli_target_mol_m2 - crop.dli_tolerance_mol_m2
    )
