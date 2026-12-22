"""Repeated stud details should read as pairs without bypassing the instruction replay."""

from dataclasses import replace

import pytest

from pip_agent.checks import StudContact
from pip_agent.instruction_replay import replay
from pip_agent.kit import to_ldraw
from pip_agent.sequence import SequencePlanner
from pip_agent_support import VEHICLE_PARTS, World


def row(tmp_path, count=6, *, along_z=False, order=None):
    world = World(tmp_path, assembly=True, extra={p: VEHICLE_PARTS[p] for p in ("2445", "4282")})
    kit = world.kit()
    kit.place("2445" if count == 6 else "4282", "Black", 0, 0, 0, rot=90 if along_z else 0)
    for i in order or range(count):
        offset = i * 2 + count % 2
        x, z = (0, offset) if along_z else (offset, 0)
        kit.place("3022", "White", x, 1, z)
    return world, kit.build


@pytest.mark.parametrize("count,along_z", [(6, False), (8, True)])
def test_build_mirrored_rows_from_the_middle_out(tmp_path, count, along_z):
    world, build = row(tmp_path, count, along_z=along_z)
    report = world.checker.check(build)
    assert report.ok
    plan = report.plan
    assert plan.steps == (1, 2, 2, 2, 2) + (3,) * (count - 4)
    assert not plan.together  # Independently mounted details, never an unattached bench assembly.
    middle = count // 2
    assert plan.order == (0, *(i for d in range(middle) for i in (middle - d, middle + d + 1)))
    contacts = {(0, i) for i in range(1, count + 1)}
    assert replay(to_ldraw(build, plan=plan), build.placements, plan.order, contacts) == 3


def test_mirror_pairs_follow_positions_even_when_script_order_is_scrambled(tmp_path):
    world, build = row(tmp_path, order=[5, 2, 1, 0, 3, 4])
    plan = world.checker.check(build).plan
    assert plan.order == (0, 2, 5, 3, 6, 4, 1)


@pytest.mark.parametrize("change", [{"module": "mast"}, {"step": 1}, {"color": 4}])
def test_do_not_merge_different_details_or_cross_script_boundaries(tmp_path, change):
    world, build = row(tmp_path)
    build.placements[3] = replace(build.placements[3], **change)
    plan = world.checker.check(build).plan
    assert plan.order == tuple(range(7))
    if "color" not in change:
        assert plan.steps == (1, 2, 2, 3, 4, 4, 4)


def test_leave_an_offset_row_in_its_original_order(tmp_path):
    world, build = row(tmp_path, count=8, order=range(6))
    plan = world.checker.check(build).plan
    assert plan.order == tuple(range(7))
    assert plan.steps == (1, 2, 2, 2, 2, 2, 3)


def test_odd_row_keeps_its_centre_in_the_first_step(tmp_path):
    world, build = row(tmp_path, count=7)
    plan = world.checker.check(build).plan
    assert plan.order == (0, 4, 3, 5, 2, 6, 1, 7)
    assert plan.steps == (1, 2, 2, 2, 2, 2, 3, 3)


def test_keep_the_checked_order_if_a_pair_would_block_insertion(tmp_path):
    world, build = row(tmp_path)
    contacts = [StudContact(0, i, (0, -1, 0)) for i in range(1, 7)]
    planner = SequencePlanner(world.shapes)
    assert planner.plan(build, contacts, {}).order[1] == 3
    # Once 0 and 3 are fitted, 1 can no longer be threaded into place.
    plan = planner.plan(build, contacts, {}, threaded_stops={1: {(0, 3)}})
    assert plan.order == tuple(range(7))
    assert plan.steps == (1, 2, 2, 2, 2, 2, 3)
