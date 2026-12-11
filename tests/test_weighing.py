"""Tests for the weighing calculation: known cases, properties that must hold
for any input, and rejected inputs."""

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from milling_doe.weighing import mole_fractions, precursor_masses

# Molar masses in kg/mol from IUPAC standard atomic weights
# (Li 6.94, P 30.974, S 32.06 g/mol).
M_LI2S = (2 * 6.94 + 32.06) * 1e-3
M_P2S5 = (2 * 30.974 + 5 * 32.06) * 1e-3


def test_mole_fractions_normalise() -> None:
    np.testing.assert_allclose(mole_fractions([75, 25]), [0.75, 0.25])
    np.testing.assert_allclose(mole_fractions([3, 1]), [0.75, 0.25])


def test_single_precursor_gets_all_the_mass() -> None:
    np.testing.assert_allclose(precursor_masses([1], [0.1], 0.002), [0.002])


def test_equal_molar_masses_split_by_amount() -> None:
    masses = precursor_masses([1, 3], [0.05, 0.05], 1.0)
    np.testing.assert_allclose(masses, [0.25, 0.75])


def test_li3ps4_from_li2s_and_p2s5() -> None:
    # 75 Li2S : 25 P2S5, 1 g batch. By hand:
    # 0.75 * 45.94 = 34.455 g/mol, 0.25 * 222.248 = 55.562 g/mol,
    # Li2S fraction = 34.455 / 90.017 = 0.38276.
    masses = precursor_masses([75, 25], [M_LI2S, M_P2S5], 1e-3)
    np.testing.assert_allclose(masses, [0.38276e-3, 0.61724e-3], rtol=1e-4)


amounts_and_molar_masses = st.integers(min_value=1, max_value=6).flatmap(
    lambda n: st.tuples(
        st.lists(st.floats(1e-3, 1e3), min_size=n, max_size=n),
        st.lists(st.floats(1e-3, 1.0), min_size=n, max_size=n),
    )
)
total_masses = st.floats(1e-6, 1.0)


@given(amounts_and_molar_masses, total_masses)
def test_masses_add_up_to_total(
    case: tuple[list[float], list[float]], total: float
) -> None:
    amounts, molar_masses = case
    masses = precursor_masses(amounts, molar_masses, total)
    assert masses.sum() == pytest.approx(total, rel=1e-12)
    assert np.all(masses > 0)


@given(amounts_and_molar_masses, total_masses)
def test_weighed_powders_have_target_composition(
    case: tuple[list[float], list[float]], total: float
) -> None:
    amounts, molar_masses = case
    masses = precursor_masses(amounts, molar_masses, total)
    moles = masses / np.asarray(molar_masses)
    np.testing.assert_allclose(moles / moles.sum(), mole_fractions(amounts))


@given(amounts_and_molar_masses, st.floats(1e-3, 1e3))
def test_scaling_amounts_changes_nothing(
    case: tuple[list[float], list[float]], factor: float
) -> None:
    amounts, molar_masses = case
    scaled = [a * factor for a in amounts]
    np.testing.assert_allclose(
        precursor_masses(scaled, molar_masses, 1e-3),
        precursor_masses(amounts, molar_masses, 1e-3),
    )


@pytest.mark.parametrize(
    ("amounts", "molar_masses", "total"),
    [
        ([], [], 1e-3),
        ([1, 0], [0.1, 0.1], 1e-3),
        ([1, -1], [0.1, 0.1], 1e-3),
        ([1, float("nan")], [0.1, 0.1], 1e-3),
        ([1, 1], [0.1, 0.0], 1e-3),
        ([1, 1], [0.1], 1e-3),
        ([1, 1], [0.1, 0.1], 0.0),
        ([1, 1], [0.1, 0.1], float("inf")),
    ],
)
def test_bad_input_is_rejected(
    amounts: list[float], molar_masses: list[float], total: float
) -> None:
    with pytest.raises(ValueError):
        precursor_masses(amounts, molar_masses, total)
