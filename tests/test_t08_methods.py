"""Hand-derived expectations for the T08 pairwise measures. Pure, no database. All data is synthetic."""

import pytest

from evalops import pairwise


def test_sides_are_balanced_stable_and_differ_between_reviewers():
    cases = [f"c{i:02d}" for i in range(21)]
    first = pairwise.swapped_cases(cases, 7, "alex")
    assert len(first) == 11 and first == pairwise.swapped_cases(cases[::-1], 7, "alex")
    assert first != pairwise.swapped_cases(cases, 7, "sam")
    assert [pairwise.to_candidate(s, False) for s in ("left", "right", "tie", "cannot_judge")] == ["a", "b", "tie", "cannot_judge"]
    assert [pairwise.to_candidate(s, True) for s in ("left", "right", "tie")] == ["b", "a", "tie"]


def test_agreement_reports_point_values_interval_and_sample_warnings():
    # 10 items, 8 agree. Marginals: first (a 6, b 4), second (a 6, b 4): expected .36 + .16 = .52, kappa .28/.48
    rows = [(f"f{i}", a, b) for i, (a, b) in enumerate([(0, 0)] * 5 + [(1, 1)] * 3 + [(0, 1), (1, 0)])]
    result = pairwise.agreement(rows, [0, 1, 2], weighted=False, seed=1)
    assert (result["n"], result["exact_agreement"]) == (10, 0.8)
    assert result["kappa"] == pytest.approx(0.28 / 0.48)
    low, high = result["exact_agreement_ci95"]
    assert 0.4 <= low <= 0.8 <= high <= 1.0 and result["limitations"] == ["small_sample"]
    one_family = pairwise.agreement([("same", a, b) for _, a, b in rows], [0, 1, 2], weighted=False, seed=1)
    assert one_family["exact_agreement_ci95"] is None and one_family["kappa_ci95"] is None
    assert "too_few_independent_units_for_an_interval" in one_family["limitations"]
    empty = pairwise.agreement([], [0, 1, 2], weighted=False, seed=1)
    assert (empty["exact_agreement"], empty["kappa"]) == (None, None)


def test_a_judge_that_always_picks_the_first_slot_is_fully_inconsistent():
    result = pairwise.position_effect([("a", "b")] * 4 + [(None, "a")])
    assert (result["complete_pairs"], result["swap_consistency"], result["first_position_share"]) == (4, 0.0, 1.0)
    stable = pairwise.position_effect([("a", "a"), ("b", "b"), ("tie", "tie")])
    assert (stable["swap_consistency"], stable["first_position_share"]) == (1.0, 0.5)
    assert stable["tie_rate"] == pytest.approx(1 / 3)


def test_self_preference_is_the_paired_difference_from_the_human_reference():
    # judge picks own (a) on 6 of 8, reference on 2 of 8. Four cases judge-only, none reference-only: p = 2/16.
    rows = [(f"f{i}", "a", "a") for i in range(2)] + [(f"g{i}", "a", "b") for i in range(4)] + [(f"h{i}", "b", "b") for i in range(2)]
    result = pairwise.self_preference(rows, "a", seed=3)
    assert (result["judge_prefers_own"], result["reference_prefers_own"], result["difference"]) == (0.75, 0.25, 0.5)
    assert result["mcnemar_p"] == pytest.approx(0.125)
    assert result["difference_ci95"][0] <= 0.5 <= result["difference_ci95"][1]


@pytest.mark.parametrize(("thresholds", "items", "exact", "kappa", "status"), [
    ({}, 100, 1.0, 1.0, "NO_THRESHOLD_SET"),
    ({"min_items_with_two_labels": 10, "min_exact_agreement": 0.8}, 10, 0.8, None, "MET"),
    ({"min_items_with_two_labels": 10, "min_exact_agreement": 0.8}, 9, 1.0, 1.0, "INSUFFICIENT"),
    ({"min_exact_agreement": 0.8}, 50, 0.79, 0.5, "NOT_MET"),
    ({"min_kappa": 0.6}, 50, 1.0, None, "INSUFFICIENT"),  # undefined agreement is never a pass
])
def test_thresholds_only_judge_what_the_owner_set(thresholds, items, exact, kappa, status):
    assert pairwise.threshold_verdict(thresholds, items_with_two_labels=items, exact_agreement=exact, kappa=kappa)["status"] == status
