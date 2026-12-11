"""Tests for reading formulas and the product composition: known products,
properties that must hold for any mixture, and refused formulas."""

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from milling_doe.composition import (
    FormulaError,
    parse_formula,
    product_composition,
)


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("Li2S", {"Li": 2, "S": 1}),
        ("P2S5", {"P": 2, "S": 5}),
        ("LiCl", {"Li": 1, "Cl": 1}),
        ("Ca(OH)2", {"Ca": 1, "O": 2, "H": 2}),
        ("K4[Fe(CN)6]", {"K": 4, "Fe": 1, "C": 6, "N": 6}),
        ("CuSO4·5H2O", {"Cu": 1, "S": 1, "O": 9, "H": 10}),
        ("CuSO4*5H2O", {"Cu": 1, "S": 1, "O": 9, "H": 10}),
        ("Li0.5La0.5TiO3", {"Li": 0.5, "La": 0.5, "Ti": 1, "O": 3}),
        (" Li2 S ", {"Li": 2, "S": 1}),
        ("SLi2", {"Li": 2, "S": 1}),  # PubChem's Hill order
    ],
)
def test_parse_formula(formula: str, expected: dict[str, float]) -> None:
    assert parse_formula(formula) == pytest.approx(expected)


@pytest.mark.parametrize(
    "formula",
    ["", "Li2S+", "HLi2S+", "O4S-2", "Xx2", "li2s", "Ca(OH2", "Ca)2", "2", "Li·"],
)
def test_unreadable_formulas_are_refused(formula: str) -> None:
    with pytest.raises(FormulaError):
        parse_formula(formula)


@pytest.mark.parametrize(
    ("formulas", "amounts", "product"),
    [
        (["Li2S", "P2S5"], [75, 25], "Li3PS4"),
        (["Li2S", "P2S5"], [3, 1], "Li3PS4"),
        (["Li2S", "P2S5"], [70, 30], "Li7P3S11"),
        (["Na2S", "P2S5"], [75, 25], "Na3PS4"),
        (["Li2S", "P2S5", "LiCl"], [5, 1, 2], "Li6PS5Cl"),
        (["Li2O", "ZrO2"], [1, 1], "Li2ZrO3"),
        (["P4S10"], [1], "P2S5"),
    ],
)
def test_known_products(
    formulas: list[str], amounts: list[float], product: str
) -> None:
    assert product_composition(formulas, amounts).formula == product


def test_atom_fractions_of_li3ps4() -> None:
    c = product_composition(["Li2S", "P2S5"], [75, 25])
    assert c.atom_fractions == pytest.approx({"Li": 3 / 8, "P": 1 / 8, "S": 4 / 8})
    assert list(c.atom_fractions) == ["Li", "P", "S"]


def test_ratios_without_small_whole_numbers_give_decimals() -> None:
    c = product_composition(["Li2S", "P2S5"], [math.pi, 1])
    # Li 2π, P 2, S π + 5, scaled so the smallest count (P) is 1.
    assert c.formula == "Li3.142PS4.071"


def test_ions_and_mismatched_lists_are_refused() -> None:
    with pytest.raises(FormulaError):
        product_composition(["HLi2S+", "P2S5"], [75, 25])
    with pytest.raises(ValueError, match="formulas"):
        product_composition(["Li2S"], [75, 25])


amounts = st.lists(st.floats(min_value=0.01, max_value=1000), min_size=2, max_size=2)


@given(amounts, st.floats(min_value=0.01, max_value=100))
def test_scaling_the_amounts_changes_nothing(a: list[float], k: float) -> None:
    first = product_composition(["Li2S", "P2S5"], a)
    second = product_composition(["Li2S", "P2S5"], [k * v for v in a])
    assert second.atom_fractions == pytest.approx(first.atom_fractions)


@given(amounts)
def test_atoms_are_conserved(a: list[float]) -> None:
    """Atom fractions match the atoms counted precursor by precursor."""
    c = product_composition(["Li2S", "P2S5"], a)
    x = [v / sum(a) for v in a]
    li, p, s = 2 * x[0], 2 * x[1], x[0] + 5 * x[1]
    total = li + p + s
    assert sum(c.atom_fractions.values()) == pytest.approx(1)
    assert c.atom_fractions == pytest.approx(
        {"Li": li / total, "P": p / total, "S": s / total}
    )


@given(st.integers(1, 20), st.integers(1, 20))
def test_product_formula_has_the_atom_ratios(a: int, b: int) -> None:
    """Reading the product formula back gives the computed atom fractions."""
    c = product_composition(["Li2S", "P2S5"], [a, b])
    counts = parse_formula(c.formula)
    total = sum(counts.values())
    assert {el: n / total for el, n in counts.items()} == pytest.approx(
        c.atom_fractions, rel=1e-3
    )
