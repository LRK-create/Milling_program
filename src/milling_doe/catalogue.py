"""Catalogue of planetary ball mills, grinding jars and ball materials.

The data file ``data/planetary_mills.json`` holds values as the suppliers state
them (rpm, ml, mm, g/cm³, g), with the source page of each entry. It holds
only values read verbatim from those pages; any other value is None or absent.
This module reads it and converts every quantity to SI: rad/s, m³, m, kg/m³
and kg.
"""

import json
import math
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

CATALOGUE_FILE = "planetary_mills.json"
FORMAT_VERSION = 1

_RPM_TO_RAD_PER_S = 2.0 * math.pi / 60.0
_ML_TO_M3 = 1e-6
_MM_TO_M = 1e-3
_G_PER_CM3_TO_KG_PER_M3 = 1e3
_G_TO_KG = 1e-3


@dataclass(frozen=True)
class BallMaterial:
    """A grinding-ball material as one supplier specifies it."""

    supplier: str
    material: str
    density: float
    """kg/m³"""
    sources: tuple[str, ...]
    notes: str


@dataclass(frozen=True)
class Mill:
    """A planetary ball mill model."""

    id: str
    supplier: str
    model: str
    order_number: str | None
    speed_ratio: float
    """Jar speed relative to the sun wheel; negative means opposite direction."""
    sun_speed_range: tuple[float, float]
    """rad/s"""
    grinding_stations: int
    effective_diameter: float | None
    """m, or None where the supplier page could not be read reliably."""
    max_feed_size: float
    """m"""
    jar_line: str
    jar_volumes: tuple[float, ...]
    """m³"""
    sources: tuple[str, ...]
    notes: str


@dataclass(frozen=True)
class BallCharge:
    """Recommended number of balls of one diameter for a jar."""

    diameter: float
    """m"""
    count_range: tuple[int, int]


@dataclass(frozen=True)
class Jar:
    """A grinding jar size, available in one or more materials."""

    id: str
    supplier: str
    jar_line: str
    nominal_volume: float
    """m³"""
    materials: dict[str, str | None]
    """Material name to order number."""
    sample_volume_range: tuple[float, float]
    """m³, recommended amount of sample."""
    max_feed_size: float | None
    """m"""
    ball_charge: tuple[BallCharge, ...]
    small_ball_mass: dict[str, float]
    """kg of balls of 3 mm or less, by ball material."""
    sources: tuple[str, ...]
    notes: str


@dataclass(frozen=True)
class Catalogue:
    """Everything in the catalogue file, in SI units."""

    retrieved: str
    sources: dict[str, str]
    """Source key to URL."""
    ball_materials: tuple[BallMaterial, ...]
    mills: tuple[Mill, ...]
    jars: tuple[Jar, ...]

    def mill(self, mill_id: str) -> Mill:
        """Return the mill with this id."""
        for mill in self.mills:
            if mill.id == mill_id:
                return mill
        raise KeyError(f"no mill with id {mill_id!r}")

    def jars_for(self, mill: Mill) -> tuple[Jar, ...]:
        """Return the jars that fit this mill."""
        return tuple(
            jar
            for jar in self.jars
            if jar.jar_line == mill.jar_line
            and any(math.isclose(jar.nominal_volume, v) for v in mill.jar_volumes)
        )

    def ball_density(self, supplier: str, material: str) -> float:
        """Return the ball density in kg/m³ given by this supplier."""
        for ball in self.ball_materials:
            if ball.supplier == supplier and ball.material == material:
                return ball.density
        raise KeyError(f"{supplier} gives no density for {material!r}")


def _pair(values: Any, scale: float) -> tuple[float, float]:
    low, high = values
    return float(low) * scale, float(high) * scale


def _ball_material(entry: Any) -> BallMaterial:
    return BallMaterial(
        supplier=str(entry["supplier"]),
        material=str(entry["material"]),
        density=float(entry["density_g_per_cm3"]) * _G_PER_CM3_TO_KG_PER_M3,
        sources=tuple(entry["sources"]),
        notes=str(entry.get("notes", "")),
    )


def _mill(entry: Any) -> Mill:
    order_number = entry["order_number"]
    diameter = entry["effective_diameter_mm"]
    return Mill(
        id=str(entry["id"]),
        supplier=str(entry["supplier"]),
        model=str(entry["model"]),
        order_number=None if order_number is None else str(order_number),
        speed_ratio=float(entry["speed_ratio"]),
        sun_speed_range=_pair(entry["sun_speed_rpm"], _RPM_TO_RAD_PER_S),
        grinding_stations=int(entry["grinding_stations"]),
        effective_diameter=None if diameter is None else float(diameter) * _MM_TO_M,
        max_feed_size=float(entry["max_feed_size_mm"]) * _MM_TO_M,
        jar_line=str(entry["jar_line"]),
        jar_volumes=tuple(float(v) * _ML_TO_M3 for v in entry["jar_volumes_ml"]),
        sources=tuple(entry["sources"]),
        notes=str(entry["notes"]),
    )


def _jar(entry: Any) -> Jar:
    max_feed = entry["max_feed_size_mm"]
    return Jar(
        id=str(entry["id"]),
        supplier=str(entry["supplier"]),
        jar_line=str(entry["jar_line"]),
        nominal_volume=float(entry["nominal_volume_ml"]) * _ML_TO_M3,
        materials={str(k): v for k, v in entry["materials"].items()},
        sample_volume_range=_pair(entry["sample_volume_ml"], _ML_TO_M3),
        max_feed_size=None if max_feed is None else float(max_feed) * _MM_TO_M,
        ball_charge=tuple(
            BallCharge(
                diameter=float(c["diameter_mm"]) * _MM_TO_M,
                count_range=(int(c["count"][0]), int(c["count"][1])),
            )
            for c in entry["ball_charge"]
        ),
        small_ball_mass={
            str(k): float(v) * _G_TO_KG for k, v in entry["small_ball_mass_g"].items()
        },
        sources=tuple(entry["sources"]),
        notes=str(entry["notes"]),
    )


def parse_catalogue(data: Any) -> Catalogue:
    """Build a catalogue from the decoded JSON of a catalogue file."""
    version = data["format_version"]
    if version != FORMAT_VERSION:
        raise ValueError(
            f"catalogue format version {version}, expected {FORMAT_VERSION}"
        )
    return Catalogue(
        retrieved=str(data["retrieved"]),
        sources={str(k): str(v) for k, v in data["sources"].items()},
        ball_materials=tuple(_ball_material(e) for e in data["ball_materials"]),
        mills=tuple(_mill(e) for e in data["mills"]),
        jars=tuple(_jar(e) for e in data["jars"]),
    )


@cache
def load_catalogue() -> Catalogue:
    """Load the catalogue shipped with the package."""
    text = (
        resources.files("milling_doe")
        .joinpath("data", CATALOGUE_FILE)
        .read_text(encoding="utf-8")
    )
    return parse_catalogue(json.loads(text))
