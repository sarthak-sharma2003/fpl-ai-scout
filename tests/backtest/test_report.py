import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "backtest_report", Path(__file__).parents[2] / "scripts" / "backtest_report.py")
bt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bt)


def _runs(gains):
    """Four seasons of ten weeks. Seed 1 is 3 a week better for both setups."""
    return [{"season": s, "average": [50] * 10, "results": [
        {"prep": {"SEED": seed}, "cfg": cfg, "squad": squad, "hits": 0, "transfers": 0,
         "held": [], "gw_scores": [55 + squad + 3 * seed + (gain if cfg else 0)] * 10}
        for seed in (0, 1) for cfg in ({}, {"x": 1}) for squad in (0, 1)]}
        for s, gain in zip(bt.JUDGED, gains, strict=True)]


def _verdict(gains):
    return next(ln for ln in bt.report(_runs(gains)).splitlines() if ln.startswith("| x=1"))


def test_a_setup_ships_only_on_size_and_on_three_seasons():
    assert "+1.25" in _verdict([2, 2, 2, -1]) and _verdict([2, 2, 2, -1]).endswith("SHIP |")
    assert _verdict([4, 4, -1, -1]).endswith("delete |")  # +1.5, but only two seasons
    assert _verdict([0.9] * 4).endswith("delete |")


def test_the_seed_is_a_repeat_and_reports_the_noise():
    text = bt.report(_runs([2, 2, 2, 2]))
    assert "SEED" not in text and "2 seeds a side: 1.06 a week" in text  # sqrt(2 x 4.5 / 8)
    assert "16/16" in text  # 4 seasons x 2 squads x 2 seeds, each against its own twin
