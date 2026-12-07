"""MCP server tools for scenario selection, per-hour import caps and DLI bounds."""

from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("mcp")

from mcp.server.mcpserver.exceptions import ToolError

from kasflex.config import ScenarioConfig
from kasflex.mcp_server import get_day_context, mcp, plan_day
from kasflex.resources import default_config_path
from kasflex.ui.server import UiServer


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


@pytest.mark.parametrize(
    "bad_caps",
    [
        {"16": True},
        {"16": False},
    ],
)
def test_mcp_dispatch_rejects_boolean_caps_before_planner(bad_caps, monkeypatch):
    calls: list[tuple] = []

    def spy_run(self, *args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("UiServer.run must not be called for invalid caps")

    monkeypatch.setattr(UiServer, "run", spy_run)
    with pytest.raises(ToolError):
        asyncio.run(
            mcp.call_tool(
                "plan_day",
                {
                    "scenario_id": "grid-notice",
                    "prefer_stored_heat": False,
                    "import_caps": bad_caps,
                },
            )
        )
    assert calls == []


def test_mcp_dispatch_accepts_int_and_float_caps():
    res = asyncio.run(
        mcp.call_tool(
            "plan_day",
            {
                "scenario_id": "grid-notice",
                "prefer_stored_heat": False,
                "import_caps": {"16": 1500, "17": 1500.0, "18": 1500, "19": 1500.5},
            },
        )
    )
    assert res.is_error is False
    assert res.structured_content is not None
    assert res.structured_content["accepted"] is True
    for row in res.structured_content["plan"]:
        if row["hour"] in {16, 17, 18}:
            assert row["grid_import_kw"] <= 1500.0 + 1e-6
        elif row["hour"] == 19:
            assert row["grid_import_kw"] <= 1500.5 + 1e-6


@pytest.mark.parametrize(
    "bad_caps",
    [
        {"16": 1000.0, "016": 1500.0},
        {"016": 1500.0, "16": 1000.0},
        {"016": 1500.0},
        {"+16": 1500.0},
        {"1_6": 1500.0},
        {"16": 1000.0, 16: 1500.0},
        {16: 1500.0, "16": 1000.0},
    ],
)
def test_plan_day_rejects_duplicate_or_noncanonical_hours(bad_caps, monkeypatch):
    calls: list[tuple] = []

    def spy_run(self, *args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("UiServer.run must not be called for duplicate/noncanonical hours")

    monkeypatch.setattr(UiServer, "run", spy_run)
    with pytest.raises(ValueError):
        plan_day(scenario_id="grid-notice", prefer_stored_heat=False, import_caps=bad_caps)
    assert calls == []


@pytest.mark.parametrize(
    "bad_caps",
    [
        {"16": 1000, "016": 1500},
        {"016": 1500, "16": 1000},
    ],
)
def test_mcp_dispatch_rejects_duplicate_hours_both_orders(bad_caps, monkeypatch):
    calls: list[tuple] = []

    def spy_run(self, *args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("UiServer.run must not be called for duplicate hours")

    monkeypatch.setattr(UiServer, "run", spy_run)
    with pytest.raises(ToolError):
        asyncio.run(
            mcp.call_tool(
                "plan_day",
                {
                    "scenario_id": "grid-notice",
                    "prefer_stored_heat": False,
                    "import_caps": bad_caps,
                },
            )
        )
    assert calls == []
