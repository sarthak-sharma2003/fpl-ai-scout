"""The matchdays UEFA has not listed yet, and the end of the season."""
import json
from dataclasses import replace
from datetime import timedelta

from test_pipeline_knockout import FUTURE, _ctx, _league, _players

from uclscout import feeds, publish, squadfile


def _published(tmp_path, ctx):
    held = squadfile.HeldSquad(
        frozenset(p.id for p in ctx.players[:15]), 9, 5.0, True, True)
    publish.build(ctx, tmp_path, held=held, time_limit=20)
    return held, json.loads((tmp_path / "plan.json").read_text())


def test_a_round_not_drawn_yet_has_no_deadline_and_is_not_applied(tmp_path):
    """The feed's deadline still belonged to matchday 8, so its moves for the
    matchday 9 rebuild were booked weeks before anyone could make them."""
    ctx = _ctx(8, _league(played_upto=8))
    ctx.matchdays = [replace(m, deadline=feeds.datetime.now(feeds.UTC)
                             - timedelta(hours=1)) for m in ctx.matchdays]
    held, plan = _published(tmp_path, ctx)
    assert (plan["matchday"], plan["deadline"], plan["maxPerClub"]) == (9, None, 4)
    assert plan["actions"][0]["unlimited"]
    assert plan["checklist"] == [] and plan["wait"] == ""
    assert plan["chips"]["wildcard"]["say"] == "Wildcard. Already used."
    assert squadfile.advance(held, plan, now=FUTURE + timedelta(days=99),
                             next_matchday=10) is None


def test_after_the_final_there_is_nothing_left_to_plan(tmp_path):
    ctx = _ctx(18, _league(played_upto=8))
    _, plan = _published(tmp_path, ctx)
    assert plan["seasonOver"] and plan["deadline"] is None and plan["actions"] == []


def test_names_typed_into_the_squad_file_become_ids(tmp_path):
    f = tmp_path / "squad.txt"
    f.write_text("# matchday: 7\n12  # GK P12\nSørloth\nNobody Atall\n")
    people = [replace(_players()[0], id=1, name="A. Sorloth", selected_pct=1.0),
              replace(_players()[0], id=2, name="A. Sorloth", selected_pct=9.0)]
    assert squadfile.name_to_id(f, people) == ["Nobody Atall"]
    assert squadfile.read(f).ids == {12, 2}
