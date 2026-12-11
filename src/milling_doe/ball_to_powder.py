"""Ball-to-powder ratio and jar filling for a milling setup.

With n balls of diameter d and density rho_b, and powders of mass m_i and
density rho_i in a jar of volume V_jar:

    V_b = n pi d^3 / 6,  m_b = rho_b V_b,  V_p = sum_i m_i / rho_i

Balls plus powder (solid volumes, no packing correction) must not fill more
than 1/3 of the jar. All quantities are SI: m, m^3, kg, kg/m^3.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

MAX_FILLING = 1.0 / 3.0
"""Largest allowed (V_b + V_p) / V_jar."""

_ROUNDING = 1e-12
"""Relative slack so a setup exactly at the limit is not refused by
floating-point rounding."""


@dataclass(frozen=True)
class JarFilling:
    """Ball-to-powder ratios and jar filling of an accepted setup."""

    ball_mass: float
    """kg"""
    ball_volume: float
    """m^3"""
    powder_mass: float
    """kg"""
    powder_volume: float
    """m^3"""
    jar_volume: float
    """m^3"""

    @property
    def gravimetric_ratio(self) -> float:
        """Ball mass over powder mass."""
        return self.ball_mass / self.powder_mass

    @property
    def volumetric_ratio(self) -> float:
        """Ball volume over powder volume."""
        return self.ball_volume / self.powder_volume

    @property
    def ball_filling(self) -> float:
        """Fraction of the jar filled by balls."""
        return self.ball_volume / self.jar_volume

    @property
    def powder_filling(self) -> float:
        """Fraction of the jar filled by powder."""
        return self.powder_volume / self.jar_volume

    @property
    def total_filling(self) -> float:
        """Fraction of the jar filled by balls and powder together."""
        return (self.ball_volume + self.powder_volume) / self.jar_volume


class OverfilledJarError(ValueError):
    """Balls plus powder fill more than 1/3 of the jar.

    Carries what would fit: ``max_balls`` with the same powder, and
    ``max_powder_mass`` (kg, same composition) with the same balls. Either is
    0 when even nothing of it fits.
    """

    def __init__(
        self, total_filling: float, max_balls: int, max_powder_mass: float
    ) -> None:
        self.total_filling = total_filling
        self.max_balls = max_balls
        self.max_powder_mass = max_powder_mass
        super().__init__(
            f"balls and powder fill {total_filling:.1%} of the jar, more than "
            f"the allowed {MAX_FILLING:.1%}. With this powder at most "
            f"{max_balls} balls fit; with these balls at most "
            f"{max_powder_mass * 1e3:.4g} g of powder fits."
        )


def _positive(value: float, name: str) -> None:
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be positive and finite")


def ball_volume(n_balls: int, diameter: float) -> float:
    """Solid volume in m^3 of n balls of the given diameter in m."""
    if n_balls < 0:
        raise ValueError("n_balls must not be negative")
    _positive(diameter, "diameter")
    return n_balls * math.pi * diameter**3 / 6.0


def powder_volume(masses: Sequence[float], densities: Sequence[float]) -> float:
    """Solid volume in m^3 of powders with these masses (kg) and densities
    (kg/m^3)."""
    m = np.asarray(masses, dtype=np.float64)
    rho = np.asarray(densities, dtype=np.float64)
    if m.ndim != 1 or m.size == 0 or m.shape != rho.shape:
        raise ValueError("give one mass and one density per powder")
    if not (np.all(np.isfinite(m)) and np.all(np.isfinite(rho))):
        raise ValueError("masses and densities must be finite")
    if np.any(m <= 0) or np.any(rho <= 0):
        raise ValueError("masses and densities must be positive")
    return float(np.sum(m / rho))


def jar_filling(
    n_balls: int,
    ball_diameter: float,
    ball_density: float,
    powder_masses: Sequence[float],
    powder_densities: Sequence[float],
    jar_volume: float,
) -> JarFilling:
    """Return the ball-to-powder ratios and jar filling of a setup.

    Raises
    ------
    OverfilledJarError
        If balls plus powder fill more than 1/3 of the jar.
    """
    if n_balls < 1:
        raise ValueError("n_balls must be at least 1")
    _positive(ball_density, "ball_density")
    _positive(jar_volume, "jar_volume")
    v_ball = ball_volume(n_balls, ball_diameter)
    v_powder = powder_volume(powder_masses, powder_densities)
    m_powder = float(np.sum(powder_masses))

    limit = MAX_FILLING * jar_volume
    allowed = limit * (1.0 + _ROUNDING)
    if v_ball + v_powder > allowed:
        one_ball = ball_volume(1, ball_diameter)
        # Ball count uses the same slack as the check, so a count that fits
        # exactly is not lost to rounding in the division.
        max_balls = max(0, math.floor((allowed - v_powder) / one_ball))
        # Powder mass uses the exact limit, so recomputing the filling from it
        # stays inside the slack.
        max_powder = max(0.0, m_powder * (limit - v_ball) / v_powder)
        raise OverfilledJarError(
            (v_ball + v_powder) / jar_volume, max_balls, max_powder
        )

    return JarFilling(
        ball_mass=ball_density * v_ball,
        ball_volume=v_ball,
        powder_mass=m_powder,
        powder_volume=v_powder,
        jar_volume=jar_volume,
    )
