"""Tests for the ball-to-powder ratio and jar filling: a hand-calculated case,
the 1/3 filling limit and what fits, properties for random setups, and
rejected inputs."""

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from milling_doe.ball_to_powder import (
    MAX_FILLING,
    OverfilledJarError,
    ball_volume,
    jar_filling,
    powder_volume,
)


def test_ball_volume_of_one_10_mm_ball() -> None:
    # pi/6 * (1 cm)^3 = 0.5235988 cm^3
    assert ball_volume(1, 0.010) == pytest.approx(0.5235988e-6)


def test_powder_volume_adds_up() -> None:
    # 1 g at 2 g/cm^3 + 3 g at 3 g/cm^3 = 0.5 + 1.0 cm^3
    assert powder_volume([1e-3, 3e-3], [2000, 3000]) == pytest.approx(1.5e-6)


def test_hand_calculated_setup() -> None:
    # 10 zirconia balls of 10 mm (6.05 g/cm^3), 1 g powder at 2 g/cm^3, 50 ml.
    # V_b = 5.235988 cm^3, m_b = 31.6777 g, V_p = 0.5 cm^3.
    result = jar_filling(10, 0.010, 6050, [1e-3], [2000], 50e-6)
    assert result.ball_mass == pytest.approx(31.6777e-3, rel=1e-5)
    assert result.gravimetric_ratio == pytest.approx(31.6777, rel=1e-5)
    assert result.volumetric_ratio == pytest.approx(10.471976, rel=1e-6)
    assert result.ball_filling == pytest.approx(0.10471976, rel=1e-6)
    assert result.powder_filling == pytest.approx(0.01)
    assert result.total_filling == pytest.approx(0.11471976, rel=1e-6)


def test_overfilled_jar_is_refused_with_what_fits() -> None:
    # 4 balls of 20 mm in a 50 ml jar: 16.755 cm^3 of balls alone is 33.5 %.
    with pytest.raises(OverfilledJarError) as info:
        jar_filling(4, 0.020, 6050, [1e-3], [2000], 50e-6)
    error = info.value
    assert error.total_filling == pytest.approx((16.75516 + 0.5) / 50, rel=1e-5)
    # (50/3 - 0.5) / 4.18879 = 3.86, so 3 balls fit.
    assert error.max_balls == 3
    # The balls alone exceed 1/3, so no powder fits.
    assert error.max_powder_mass == 0.0


def test_setup_exactly_at_the_limit_is_accepted() -> None:
    v_ball = ball_volume(1, 0.010)
    jar = 3 * (v_ball + 0.5e-6)  # one ball + 1 g at 2 g/cm^3 fill exactly 1/3
    result = jar_filling(1, 0.010, 6050, [1e-3], [2000], jar)
    assert result.total_filling == pytest.approx(MAX_FILLING)


setups = st.tuples(
    st.integers(1, 3000),  # balls
    st.sampled_from([0.003, 0.005, 0.010, 0.015, 0.020, 0.030, 0.040]),  # m
    st.floats(2000, 16000),  # ball density, kg/m^3
    st.lists(
        st.tuples(st.floats(1e-5, 0.5), st.floats(500, 10000)), min_size=1, max_size=4
    ),  # powder (mass kg, density kg/m^3)
    st.sampled_from([12e-6, 45e-6, 80e-6, 250e-6, 500e-6]),  # jar, m^3
)


@given(setups)
def test_accepted_or_refused_consistently(
    setup: tuple[int, float, float, list[tuple[float, float]], float],
) -> None:
    n, d, rho_b, powders, jar = setup
    masses = [m for m, _ in powders]
    densities = [rho for _, rho in powders]
    try:
        result = jar_filling(n, d, rho_b, masses, densities, jar)
    except OverfilledJarError as error:
        assert error.total_filling > MAX_FILLING
        # The largest ball count it names fits, and one more does not.
        if error.max_balls >= 1:
            jar_filling(error.max_balls, d, rho_b, masses, densities, jar)
        with pytest.raises(OverfilledJarError):
            jar_filling(error.max_balls + 1, d, rho_b, masses, densities, jar)
        # The largest batch mass it names, same composition, fills exactly 1/3.
        if error.max_powder_mass > 0:
            scale = error.max_powder_mass / sum(masses)
            scaled = [m * scale for m in masses]
            refill = jar_filling(n, d, rho_b, scaled, densities, jar)
            assert refill.total_filling == pytest.approx(MAX_FILLING)
    else:
        assert result.total_filling <= MAX_FILLING * (1 + 1e-12)
        assert result.total_filling == pytest.approx(
            result.ball_filling + result.powder_filling
        )
        assert result.gravimetric_ratio == pytest.approx(
            rho_b * ball_volume(n, d) / sum(masses)
        )
        assert result.volumetric_ratio == pytest.approx(
            result.ball_filling / result.powder_filling
        )


@pytest.mark.parametrize(
    ("n", "d", "rho_b", "masses", "densities", "jar"),
    [
        (0, 0.01, 6050, [1e-3], [2000], 50e-6),
        (1, 0.0, 6050, [1e-3], [2000], 50e-6),
        (1, 0.01, -1, [1e-3], [2000], 50e-6),
        (1, 0.01, 6050, [], [], 50e-6),
        (1, 0.01, 6050, [1e-3], [], 50e-6),
        (1, 0.01, 6050, [0.0], [2000], 50e-6),
        (1, 0.01, 6050, [1e-3], [math.nan], 50e-6),
        (1, 0.01, 6050, [1e-3], [2000], 0.0),
    ],
)
def test_bad_input_is_rejected(
    n: int,
    d: float,
    rho_b: float,
    masses: list[float],
    densities: list[float],
    jar: float,
) -> None:
    with pytest.raises(ValueError):
        jar_filling(n, d, rho_b, masses, densities, jar)
