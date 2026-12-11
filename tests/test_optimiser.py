"""Tests for the Bayesian optimiser: starting design, model suggestions, and
reproducibility."""

import math

import numpy as np
import pytest
import torch

from milling_doe.optimiser import (
    MIN_TIME_FRACTION,
    N_START,
    Observation,
    starting_design,
    suggest_next,
)

RPM = 2 * math.pi / 60
SPEEDS = (100 * RPM, 650 * RPM)
MAX_TIME = 4 * 3600.0

OBSERVED = [
    Observation(240 * RPM, 3600.0, 0.26),
    Observation(510 * RPM, 10800.0, 0.61),
    Observation(400 * RPM, 7200.0, 0.55),
]


def test_starting_design_is_a_centred_latin_hypercube() -> None:
    design = starting_design(seed=0)
    assert design.shape == (N_START, 2)
    for column in design.T:
        # one point at the centre of each stratum
        centres = (np.arange(N_START) + 0.5) / N_START
        np.testing.assert_allclose(np.sort(column), centres)


def test_first_suggestions_come_from_the_starting_design() -> None:
    design = starting_design(seed=0)
    for k in range(N_START):
        suggestion = suggest_next(OBSERVED[:k], SPEEDS, MAX_TIME)
        assert not suggestion.from_model
        assert suggestion.uncertainty is None
        assert suggestion.speed == pytest.approx(
            SPEEDS[0] + design[k, 0] * (SPEEDS[1] - SPEEDS[0])
        )
        assert suggestion.time == pytest.approx(design[k, 1] * MAX_TIME)
        assert suggestion.time > 0


def test_model_suggestion_lies_inside_the_search_space() -> None:
    suggestion = suggest_next(OBSERVED, SPEEDS, MAX_TIME)
    assert suggestion.from_model
    assert SPEEDS[0] <= suggestion.speed <= SPEEDS[1]
    assert MIN_TIME_FRACTION * MAX_TIME <= suggestion.time <= MAX_TIME
    assert suggestion.predicted_conversion is not None
    assert 0.0 <= suggestion.predicted_conversion <= 1.0
    assert suggestion.uncertainty is not None and suggestion.uncertainty >= 0


def test_same_experiments_give_the_same_suggestion() -> None:
    first = suggest_next(OBSERVED, SPEEDS, MAX_TIME, seed=3)
    second = suggest_next(OBSERVED, SPEEDS, MAX_TIME, seed=3)
    assert first == second


def test_suggestion_does_not_change_global_random_state() -> None:
    torch.manual_seed(123)
    expected = torch.rand(1)
    torch.manual_seed(123)
    suggest_next(OBSERVED, SPEEDS, MAX_TIME)
    assert torch.rand(1) == expected


def test_all_zero_conversions_still_give_a_suggestion() -> None:
    zeros = [Observation(o.speed, o.time, 0.0) for o in OBSERVED]
    suggestion = suggest_next(zeros, SPEEDS, MAX_TIME)
    assert suggestion.from_model
    assert SPEEDS[0] <= suggestion.speed <= SPEEDS[1]


@pytest.mark.parametrize(
    ("speeds", "max_time", "conversion"),
    [
        ((0.0, 10.0), 60.0, 0.5),
        ((10.0, 5.0), 60.0, 0.5),
        ((5.0, 10.0), 0.0, 0.5),
        ((5.0, 10.0), 60.0, 1.5),
    ],
)
def test_bad_input_is_rejected(
    speeds: tuple[float, float], max_time: float, conversion: float
) -> None:
    with pytest.raises(ValueError):
        suggest_next([Observation(7.0, 30.0, conversion)], speeds, max_time)
