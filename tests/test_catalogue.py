"""Tests for the mill and jar catalogue: it loads, converts to SI, and is
internally consistent."""

import math

import pytest

from milling_doe.catalogue import (
    BallMaterial,
    Catalogue,
    Jar,
    Mill,
    load_catalogue,
    parse_catalogue,
)


@pytest.fixture
def catalogue() -> Catalogue:
    return load_catalogue()


def test_only_retsch_and_fritsch(catalogue: Catalogue) -> None:
    suppliers = {m.supplier for m in catalogue.mills}
    assert suppliers == {"Retsch", "Fritsch"}


def test_ids_are_unique(catalogue: Catalogue) -> None:
    mill_ids = [m.id for m in catalogue.mills]
    jar_ids = [j.id for j in catalogue.jars]
    assert len(mill_ids) == len(set(mill_ids))
    assert len(jar_ids) == len(set(jar_ids))


def test_pm100_converted_to_si(catalogue: Catalogue) -> None:
    pm100 = catalogue.mill("retsch-pm100")
    low, high = pm100.sun_speed_range
    assert low == pytest.approx(100 * 2 * math.pi / 60)
    assert high == pytest.approx(650 * 2 * math.pi / 60)
    assert pm100.max_feed_size == pytest.approx(0.010)
    assert max(pm100.jar_volumes) == pytest.approx(500e-6)


def test_ball_density_in_kg_per_m3(catalogue: Catalogue) -> None:
    assert catalogue.ball_density("Retsch", "zirconia") == pytest.approx(6050)
    assert catalogue.ball_density("Fritsch", "zirconia") == pytest.approx(5700)


def test_every_source_key_exists(catalogue: Catalogue) -> None:
    entries: list[Mill | Jar | BallMaterial] = [
        *catalogue.mills,
        *catalogue.jars,
        *catalogue.ball_materials,
    ]
    for entry in entries:
        assert entry.sources, f"{entry} has no source"
        for key in entry.sources:
            assert catalogue.sources[key].startswith("https://")


def test_every_mill_volume_has_a_jar(catalogue: Catalogue) -> None:
    for mill in catalogue.mills:
        fitting = {round(j.nominal_volume * 1e6) for j in catalogue.jars_for(mill)}
        listed = {round(v * 1e6) for v in mill.jar_volumes}
        assert fitting == listed, mill.id


def test_mill_values_are_physical(catalogue: Catalogue) -> None:
    for mill in catalogue.mills:
        low, high = mill.sun_speed_range
        assert 0 < low < high, mill.id
        assert mill.speed_ratio < 0, mill.id
        assert mill.grinding_stations >= 1, mill.id
        if mill.effective_diameter is not None:
            assert 0.05 < mill.effective_diameter < 0.5, mill.id


def test_jar_sample_fits_in_jar(catalogue: Catalogue) -> None:
    for jar in catalogue.jars:
        low, high = jar.sample_volume_range
        assert 0 <= low <= high < jar.nominal_volume, jar.id


def test_recommended_balls_fit_in_jar(catalogue: Catalogue) -> None:
    for jar in catalogue.jars:
        assert jar.materials, jar.id
        for charge in jar.ball_charge:
            n_min, n_max = charge.count_range
            assert 0 < n_min <= n_max, jar.id
            ball_volume = n_max * math.pi * charge.diameter**3 / 6
            assert ball_volume < jar.nominal_volume, (jar.id, charge)


def test_jar_materials_have_ball_densities(catalogue: Catalogue) -> None:
    for jar in catalogue.jars:
        for material in jar.small_ball_mass:
            assert catalogue.ball_density(jar.supplier, material) > 0, jar.id


def test_unknown_format_version_is_rejected() -> None:
    with pytest.raises(ValueError, match="format version"):
        parse_catalogue({"format_version": 99})
