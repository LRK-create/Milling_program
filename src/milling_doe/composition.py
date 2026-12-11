"""Chemical composition of the milled product.

Assuming every atom of the weighed precursors ends up in the product, the
amount of element e per mole of precursor mixture is

    n_e = sum_i x_i c_ie,

with x_i the mole fraction of precursor i and c_ie the number of atoms of e in
its formula. The product formula is n scaled to the smallest whole numbers,
e.g. 75 Li2S : 25 P2S5 gives Li3PS4.
"""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

from milling_doe.weighing import mole_fractions

# Pauling electronegativities, used only to order the elements in a formula:
# the least electronegative first, as inorganic formulas are written
# (Li3PS4, Li2ZrO3, Li6PS5Cl). Elements without a value go last.
ELECTRONEGATIVITY = {
    "H": 2.20, "Li": 0.98, "Be": 1.57, "B": 2.04, "C": 2.55, "N": 3.04,
    "O": 3.44, "F": 3.98, "Na": 0.93, "Mg": 1.31, "Al": 1.61, "Si": 1.90,
    "P": 2.19, "S": 2.58, "Cl": 3.16, "K": 0.82, "Ca": 1.00, "Sc": 1.36,
    "Ti": 1.54, "V": 1.63, "Cr": 1.66, "Mn": 1.55, "Fe": 1.83, "Co": 1.88,
    "Ni": 1.91, "Cu": 1.90, "Zn": 1.65, "Ga": 1.81, "Ge": 2.01, "As": 2.18,
    "Se": 2.55, "Br": 2.96, "Kr": 3.00, "Rb": 0.82, "Sr": 0.95, "Y": 1.22,
    "Zr": 1.33, "Nb": 1.6, "Mo": 2.16, "Tc": 1.9, "Ru": 2.2, "Rh": 2.28,
    "Pd": 2.20, "Ag": 1.93, "Cd": 1.69, "In": 1.78, "Sn": 1.96, "Sb": 2.05,
    "Te": 2.1, "I": 2.66, "Xe": 2.60, "Cs": 0.79, "Ba": 0.89, "La": 1.10,
    "Ce": 1.12, "Pr": 1.13, "Nd": 1.14, "Sm": 1.17, "Gd": 1.20, "Dy": 1.22,
    "Ho": 1.23, "Er": 1.24, "Tm": 1.25, "Lu": 1.27, "Hf": 1.3, "Ta": 1.5,
    "W": 2.36, "Re": 1.9, "Os": 2.2, "Ir": 2.20, "Pt": 2.28, "Au": 2.54,
    "Hg": 2.00, "Tl": 1.62, "Pb": 2.33, "Bi": 2.02, "Po": 2.0, "At": 2.2,
    "Rn": 2.2, "Fr": 0.7, "Ra": 0.9, "Ac": 1.1, "Th": 1.3, "Pa": 1.5,
    "U": 1.38, "Np": 1.36, "Pu": 1.28,
}  # fmt: skip

ELEMENTS = frozenset(
    "H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni "
    "Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I "
    "Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt "
    "Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr "
    "Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og".split()
)

# Largest factor tried when scaling the product formula to whole numbers.
MAX_MULTIPLIER = 100
# Relative tolerance for a scaled count to count as a whole number.
_WHOLE = 1e-6

_TOKEN = re.compile(r"([A-Z][a-z]?)|(\d+(?:\.\d+)?)|([()\[\]])|([·*])|(\s+)")


class FormulaError(ValueError):
    """A chemical formula that cannot be read."""


@dataclass(frozen=True)
class ProductComposition:
    """Composition of the product, assuming no atoms are lost on milling."""

    formula: str
    """Formula in the smallest whole numbers, e.g. "Li3PS4". Decimal counts
    (smallest count 1) if no factor up to MAX_MULTIPLIER gives whole numbers."""
    atom_fractions: dict[str, float]
    """Fraction of all atoms that are each element; sums to 1."""


def parse_formula(formula: str) -> dict[str, float]:
    """Count the atoms of each element in a formula.

    Reads element symbols with counts, groups in round or square brackets, and
    adducts joined by "·" or "*" with an optional leading count, e.g.
    "Li2S", "Ca(OH)2", "CuSO4·5H2O". Counts may be decimal ("Li0.5La0.5TiO3").
    Charged formulas such as PubChem's "HLi2S+" are refused: an ion is not a
    precursor powder.
    """
    text = formula.strip()
    if not text:
        raise FormulaError("the formula is empty")
    if text[-1] in "+-" or re.search(r"[+-]\d*$", text):
        raise FormulaError(f"{formula!r} is an ion, not a neutral compound")
    tokens: list[tuple[str, str]] = []
    position = 0
    while position < len(text):
        match = _TOKEN.match(text, position)
        if match is None:
            raise FormulaError(f"cannot read {formula!r} at {text[position:]!r}")
        index = match.lastindex  # every alternative is a group, so it is set
        assert index is not None
        kind = ("element", "count", "bracket", "adduct", "space")[index - 1]
        if kind != "space":
            tokens.append((kind, match.group()))
        position = match.end()

    counts: dict[str, float] = {}
    for part in _split_adducts(tokens, formula):
        factor = 1.0
        if part and part[0][0] == "count":
            factor = float(part[0][1])
            part = part[1:]
        group, rest = _parse_group(part, formula)
        if rest:
            raise FormulaError(f"unmatched bracket in {formula!r}")
        for element, n in group.items():
            counts[element] = counts.get(element, 0.0) + factor * n
    return counts


def _split_adducts(
    tokens: list[tuple[str, str]], formula: str
) -> list[list[tuple[str, str]]]:
    parts: list[list[tuple[str, str]]] = [[]]
    for token in tokens:
        if token[0] == "adduct":
            parts.append([])
        else:
            parts[-1].append(token)
    if any(not p for p in parts):
        raise FormulaError(f"empty part in {formula!r}")
    return parts


def _parse_group(
    tokens: list[tuple[str, str]], formula: str
) -> tuple[dict[str, float], list[tuple[str, str]]]:
    """Parse up to an unmatched closing bracket; return counts and the rest."""
    counts: dict[str, float] = {}
    while tokens:
        kind, value = tokens[0]
        if kind == "element":
            if value not in ELEMENTS:
                raise FormulaError(f"{value!r} in {formula!r} is not an element")
            inner = {value: 1.0}
            tokens = tokens[1:]
        elif value in "([":
            inner, tokens = _parse_group(tokens[1:], formula)
            closing = ")" if value == "(" else "]"
            if not tokens or tokens[0][1] != closing:
                raise FormulaError(f"unmatched bracket in {formula!r}")
            tokens = tokens[1:]
        elif value in ")]":
            return counts, tokens
        else:
            raise FormulaError(f"misplaced number {value!r} in {formula!r}")
        n = 1.0
        if tokens and tokens[0][0] == "count":
            n = float(tokens[0][1])
            tokens = tokens[1:]
        for element, m in inner.items():
            counts[element] = counts.get(element, 0.0) + n * m
    if not counts:
        raise FormulaError(f"empty group in {formula!r}")
    return counts, tokens


def product_composition(
    formulas: Sequence[str], amounts: Sequence[float]
) -> ProductComposition:
    """Composition of the product of mixing precursors in molar amounts.

    ``amounts`` are relative molar amounts, as for the weighing.
    """
    x = mole_fractions(amounts)
    if len(formulas) != x.size:
        raise ValueError(
            f"got {len(formulas)} formulas but {x.size} amounts; "
            "give one of each per precursor"
        )
    moles: dict[str, float] = {}
    for fraction, formula in zip(x, formulas, strict=True):
        for element, n in parse_formula(formula).items():
            moles[element] = moles.get(element, 0.0) + float(fraction) * n
    moles = {el: n for el, n in moles.items() if n > 0}
    if not moles:
        raise FormulaError("the precursors contain no atoms")
    order = sorted(moles, key=lambda el: (ELECTRONEGATIVITY.get(el, math.inf), el))
    total = sum(moles.values())
    return ProductComposition(
        formula=_formula(order, moles),
        atom_fractions={el: moles[el] / total for el in order},
    )


def _formula(order: list[str], moles: dict[str, float]) -> str:
    smallest = min(moles.values())
    ratios = {el: moles[el] / smallest for el in order}
    for k in range(1, MAX_MULTIPLIER + 1):
        scaled = {el: k * r for el, r in ratios.items()}
        whole = {el: round(v) for el, v in scaled.items()}
        if all(abs(scaled[el] - whole[el]) <= _WHOLE * scaled[el] for el in order):
            divisor = math.gcd(*whole.values())
            return "".join(_term(el, whole[el] // divisor) for el in order)
    return "".join(_term(el, ratios[el]) for el in order)


def _term(element: str, count: float) -> str:
    if count == 1:
        return element
    if float(count).is_integer():
        return f"{element}{int(count)}"
    return f"{element}{count:.3f}".rstrip("0").rstrip(".")
