"""Tests for the project model and its JSON files."""

import json
from pathlib import Path

import pytest

from milling_doe.ball_to_powder import OverfilledJarError
from milling_doe.project import (
    FORMAT_VERSION,
    Chemical,
    Experiment,
    MillingSetup,
    Project,
    ProjectError,
)

RPM = 2 * 3.141592653589793 / 60

LI2S = Chemical("12136-58-2", "Lithium sulfide", "Li2S", 0.04594, 75, 1660.0)
P2S5 = Chemical("1314-80-3", "Phosphorus pentasulfide", "P2S5", 0.222248, 25, 2090.0)
SETUP = MillingSetup(
    mill_name="PM 100",
    speed_range=(100 * RPM, 650 * RPM),
    jar_volume=50e-6,
    jar_material="zirconia",
    ball_material="zirconia",
    ball_density=6050.0,
    ball_diameter=0.010,
    n_balls=10,
    mill_id="retsch-pm100",
    jar_id="retsch-easyfit-50",
)


def make_project() -> Project:
    project = Project("Li3PS4", final_mass=1e-3, max_time=3600.0)
    project.chemicals = [LI2S, P2S5]
    project.setup = SETUP
    project.add_experiment(400 * RPM, 1800.0, 0.42, "2026-12-11", "first run")
    return project


def test_masses_follow_the_weighing_formula() -> None:
    masses = make_project().masses()
    assert masses.sum() == pytest.approx(1e-3)
    assert masses[0] == pytest.approx(0.38276e-3, rel=1e-4)


def test_filling_uses_masses_and_densities() -> None:
    filling = make_project().filling()
    v_powder = 0.38276e-3 / 1660 + 0.61724e-3 / 2090
    assert filling.powder_volume == pytest.approx(v_powder, rel=1e-4)
    assert filling.gravimetric_ratio == pytest.approx(31.678, rel=1e-4)


def test_filling_needs_every_density() -> None:
    project = make_project()
    project.chemicals[1] = Chemical("1314-80-3", "P2S5", "P2S5", 0.222248, 25)
    with pytest.raises(ProjectError, match="density of P2S5"):
        project.filling()


def test_overfilled_setup_is_refused() -> None:
    project = make_project()
    project.setup = MillingSetup(
        "PM 100", (1.0, 2.0), 50e-6, "zirconia", "zirconia", 6050.0, 0.020, 4
    )
    with pytest.raises(OverfilledJarError):
        project.filling()


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    project = make_project()
    path = tmp_path / "li3ps4.json"
    project.save(path)
    assert Project.load(path) == project
    data = json.loads(path.read_text())
    assert data["format_version"] == FORMAT_VERSION
    assert data["experiments"][0]["conversion"] == 0.42  # SI and fractions


def test_empty_project_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "empty.json"
    Project("empty").save(path)
    assert Project.load(path) == Project("empty")


def test_newer_format_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "future.json"
    data = make_project().to_dict()
    data["format_version"] = FORMAT_VERSION + 1
    path.write_text(json.dumps(data))
    with pytest.raises(ProjectError, match="format"):
        Project.load(path)


@pytest.mark.parametrize("text", ["not json", "{}", '{"format_version": 1}'])
def test_broken_file_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "broken.json"
    path.write_text(text)
    with pytest.raises(ProjectError):
        Project.load(path)


@pytest.mark.parametrize(
    ("speed", "time", "conversion"),
    [(0.0, 60.0, 0.5), (10.0, 0.0, 0.5), (10.0, 60.0, -0.1), (10.0, 60.0, 1.1)],
)
def test_impossible_experiment_is_refused(
    speed: float, time: float, conversion: float
) -> None:
    with pytest.raises(ProjectError):
        Experiment(speed, time, conversion, SETUP)


def test_experiment_needs_a_setup() -> None:
    with pytest.raises(ProjectError, match="setup"):
        Project("no setup").add_experiment(10.0, 60.0, 0.5)
