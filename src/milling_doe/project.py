"""A project: one material system being optimised, saved as a JSON file.

Everything is stored in SI units (kg, kg/mol, kg/m^3, m, m^3, rad/s, s) with
conversion as a fraction 0-1. The file carries a format version so older files
can still be read after the format changes.
"""

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from milling_doe.ball_to_powder import JarFilling, jar_filling
from milling_doe.composition import ProductComposition, product_composition
from milling_doe.weighing import precursor_masses

FORMAT_VERSION = 1


class ProjectError(ValueError):
    """A project is incomplete or a project file cannot be read."""


@dataclass(frozen=True)
class Chemical:
    """A precursor and its amount in the target composition."""

    cas: str
    name: str
    formula: str
    molar_mass: float
    """kg/mol"""
    amount: float
    """Relative molar amount, any positive number."""
    density: float | None = None
    """kg/m^3; None until known."""
    pubchem_cid: int | None = None
    """None if the user entered the chemical by hand."""


@dataclass(frozen=True)
class MillingSetup:
    """Mill, jar and balls. Catalogue ids are None for custom equipment."""

    mill_name: str
    speed_range: tuple[float, float]
    """Sun-wheel speed limits, rad/s."""
    jar_volume: float
    """m^3"""
    jar_material: str
    ball_material: str
    ball_density: float
    """kg/m^3"""
    ball_diameter: float
    """m"""
    n_balls: int
    mill_id: str | None = None
    jar_id: str | None = None


@dataclass(frozen=True)
class Experiment:
    """One milling run and its result."""

    speed: float
    """Sun-wheel speed, rad/s."""
    time: float
    """Total milling time, s."""
    conversion: float
    """Fraction 0-1."""
    setup: MillingSetup
    date: str = ""
    notes: str = ""

    def __post_init__(self) -> None:
        if not (math.isfinite(self.speed) and self.speed > 0):
            raise ProjectError("speed must be positive")
        if not (math.isfinite(self.time) and self.time > 0):
            raise ProjectError("milling time must be positive")
        if not (0.0 <= self.conversion <= 1.0):
            raise ProjectError("conversion must be between 0 and 1")


@dataclass
class Project:
    """Everything about one material system being optimised."""

    name: str
    final_mass: float = 1e-3
    """kg of powder in the jar."""
    max_time: float = 3600.0 * 10
    """Longest milling time the optimiser may suggest, s."""
    chemicals: list[Chemical] = field(default_factory=list)
    setup: MillingSetup | None = None
    experiments: list[Experiment] = field(default_factory=list)

    def masses(self) -> NDArray[np.float64]:
        """Mass of each chemical to weigh, kg, in the order of ``chemicals``."""
        if not self.chemicals:
            raise ProjectError("add at least one chemical")
        return precursor_masses(
            [c.amount for c in self.chemicals],
            [c.molar_mass for c in self.chemicals],
            self.final_mass,
        )

    def composition(self) -> ProductComposition:
        """Composition of the product made from the chemicals.

        Raises FormulaError if a formula cannot be read.
        """
        if not self.chemicals:
            raise ProjectError("add at least one chemical")
        return product_composition(
            [c.formula for c in self.chemicals], [c.amount for c in self.chemicals]
        )

    def filling(self) -> JarFilling:
        """Ball-to-powder ratios and jar filling of the current setup.

        Raises OverfilledJarError if the jar is more than 1/3 full.
        """
        if self.setup is None:
            raise ProjectError("choose a milling setup")
        missing = [c.name or c.cas for c in self.chemicals if c.density is None]
        if missing:
            raise ProjectError(f"enter the density of {', '.join(missing)}")
        return jar_filling(
            self.setup.n_balls,
            self.setup.ball_diameter,
            self.setup.ball_density,
            list(self.masses()),
            [c.density for c in self.chemicals if c.density is not None],
            self.setup.jar_volume,
        )

    def add_experiment(
        self,
        speed: float,
        time: float,
        conversion: float,
        date: str = "",
        notes: str = "",
    ) -> Experiment:
        """Record an experiment run with the project's current setup."""
        if self.setup is None:
            raise ProjectError("choose a milling setup before recording runs")
        experiment = Experiment(speed, time, conversion, self.setup, date, notes)
        self.experiments.append(experiment)
        return experiment

    # ── Files ────────────────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """The project as JSON-ready data."""
        return {"format_version": FORMAT_VERSION, **asdict(self)}

    def save(self, path: Path) -> None:
        """Write the project to a JSON file."""
        text = json.dumps(self.to_dict(), indent=2, ensure_ascii=False)
        path.write_text(text + "\n", encoding="utf-8")

    @classmethod
    def from_dict(cls, data: Any) -> "Project":
        """Build a project from data written by ``to_dict``."""
        try:
            version = data["format_version"]
            if version != FORMAT_VERSION:
                raise ProjectError(
                    f"project file format {version} is not supported "
                    f"(this program reads format {FORMAT_VERSION})"
                )
            return cls(
                name=str(data["name"]),
                final_mass=float(data["final_mass"]),
                max_time=float(data["max_time"]),
                chemicals=[Chemical(**c) for c in data["chemicals"]],
                setup=None if data["setup"] is None else _setup(data["setup"]),
                experiments=[
                    Experiment(**{**e, "setup": _setup(e["setup"])})
                    for e in data["experiments"]
                ],
            )
        except (KeyError, TypeError, ValueError) as error:
            if isinstance(error, ProjectError):
                raise
            raise ProjectError(f"not a valid project file: {error}") from error

    @classmethod
    def load(cls, path: Path) -> "Project":
        """Read a project from a JSON file."""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise ProjectError(f"{path.name} is not a JSON file") from error
        return cls.from_dict(data)


def _setup(data: dict[str, Any]) -> MillingSetup:
    low, high = data["speed_range"]
    return MillingSetup(**{**data, "speed_range": (float(low), float(high))})
