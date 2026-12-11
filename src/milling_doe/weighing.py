"""How much of each precursor to weigh for a target composition.

The user gives the composition as relative molar amounts (e.g. 75 : 25 for
75 Li2S : 25 P2S5) and the final batch mass. With mole fractions x_i and molar
masses M_i, the mass of precursor i is

    m_i = m_tot * x_i M_i / sum_j x_j M_j.

All quantities are SI: masses in kg, molar masses in kg/mol.
"""

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray


def _positive_finite(values: Sequence[float], name: str) -> NDArray[np.float64]:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1 or array.size == 0:
        raise ValueError(f"{name} must be a non-empty list of numbers")
    if not np.all(np.isfinite(array)) or np.any(array <= 0):
        raise ValueError(f"every value in {name} must be positive and finite")
    return array


def mole_fractions(amounts: Sequence[float]) -> NDArray[np.float64]:
    """Normalise relative molar amounts so they sum to 1.

    ``amounts`` may be any positive numbers, e.g. ``[75, 25]`` or ``[3, 1]``;
    both give ``[0.75, 0.25]``.
    """
    array = _positive_finite(amounts, "amounts")
    fractions: NDArray[np.float64] = array / array.sum()
    return fractions


def precursor_masses(
    amounts: Sequence[float],
    molar_masses: Sequence[float],
    total_mass: float,
) -> NDArray[np.float64]:
    """Return the mass of each precursor to weigh, in kg.

    Parameters
    ----------
    amounts
        Relative molar amount of each precursor, any positive numbers.
    molar_masses
        Molar mass of each precursor in kg/mol, in the same order.
    total_mass
        Final batch mass in kg. The returned masses add up to it.
    """
    x = mole_fractions(amounts)
    m_molar = _positive_finite(molar_masses, "molar_masses")
    if x.size != m_molar.size:
        raise ValueError(
            f"got {x.size} amounts but {m_molar.size} molar masses; "
            "give one of each per precursor"
        )
    if not np.isfinite(total_mass) or total_mass <= 0:
        raise ValueError("total_mass must be positive and finite")
    weights = x * m_molar
    masses: NDArray[np.float64] = total_mass * weights / weights.sum()
    return masses
