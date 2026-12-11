"""Tests for the desktop GUI, driven off screen with pytest-qt. PubChem
answers come from recorded responses."""

from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QMessageBox, QTableWidgetItem
from pytestqt.qtbot import QtBot

from milling_doe.gui.chemical_dialog import ChemicalDialog
from milling_doe.gui.main_window import MAX_RECENT, MainWindow, recent_projects
from milling_doe.gui.units import G_PER_MOL, MINUTE, RPM
from milling_doe.project import Chemical
from milling_doe.pubchem import Fetch

LI2S = Chemical("12136-58-2", "Lithium sulfide", "Li2S", 0.04594, 75, 1660.0)
P2S5 = Chemical("1314-80-3", "Phosphorus pentasulfide", "P2S5", 0.222248, 25, 2090.0)


@pytest.fixture(autouse=True)
def no_modal_dialogs(monkeypatch: pytest.MonkeyPatch) -> None:
    """A message box waits for a click that never comes in a test run, so
    any message box fails the test instead of hanging it."""

    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError(f"a message box opened: {args[1:3]}")

    for name in ("question", "warning", "information", "critical"):
        monkeypatch.setattr(QMessageBox, name, fail)


@pytest.fixture(autouse=True)
def own_settings(tmp_path: Path) -> None:
    """Keep the recent-projects list in a temporary folder, not the user's."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "prefs")
    )


@pytest.fixture
def window(qtbot: QtBot, fetch: Fetch) -> MainWindow:
    w = MainWindow(fetch=fetch)
    # Closing a changed window asks whether to discard the changes, so mark it
    # unchanged just before pytest-qt closes it.
    qtbot.addWidget(w, before_close_func=lambda w: w.setWindowModified(False))
    return w


def cell(window: MainWindow, row: int, col: int) -> QTableWidgetItem:
    item = window.chem_table.item(row, col)
    assert item is not None
    return item


def choose(window: MainWindow, mill_id: str, jar_ml: str) -> None:
    window.mill_combo.setCurrentIndex(window.mill_combo.findData(mill_id))
    window.jar_combo.setCurrentIndex(window.jar_combo.findText(jar_ml))


def test_window_opens_with_three_tabs(window: MainWindow) -> None:
    tabs = [window.tabs.tabText(i) for i in range(window.tabs.count())]
    assert tabs == ["Chemicals", "Milling Setup", "Experiments"]
    assert not window.isWindowModified()


def test_weighing_shows_masses_in_grams(window: MainWindow) -> None:
    window.add_chemical(LI2S)
    window.add_chemical(P2S5)
    weigh = [cell(window, r, 6).text() for r in range(2)]
    assert weigh == ["0.3828", "0.6172"]
    assert window.isWindowModified()


def test_final_product_composition_is_shown(window: MainWindow) -> None:
    assert window.product_atoms_label.text() == "Add the precursors."
    window.add_chemical(LI2S)
    window.add_chemical(P2S5)
    assert window.product_formula_label.text() == "Li<sub>3</sub>PS<sub>4</sub>"
    assert window.product_atoms_label.text().startswith(
        "Atoms: Li 37.5\u00a0%, P 12.5\u00a0%, S 50.0\u00a0%."
    )
    cell(window, 0, 5).setText("70")
    cell(window, 1, 5).setText("30")
    assert window.product_formula_label.text() == (
        "Li<sub>7</sub>P<sub>3</sub>S<sub>11</sub>"
    )


def test_an_ion_gives_no_product(window: MainWindow) -> None:
    window.add_chemical(replace(LI2S, formula="HLi2S+"))
    assert window.product_formula_label.text() == "—"
    assert "is an ion" in window.product_atoms_label.text()


def test_editing_an_amount_recomputes_the_masses(window: MainWindow) -> None:
    window.add_chemical(LI2S)
    window.add_chemical(P2S5)
    cell(window, 0, 5).setText("50")
    cell(window, 1, 5).setText("50")
    assert window.project.chemicals[0].amount == 50
    # 1 g batch, 50 : 50 -> Li2S mass = 1 g * 45.94 / (45.94 + 222.248)
    assert float(cell(window, 0, 6).text()) == pytest.approx(
        0.04594 / (0.04594 + 0.222248), abs=1e-4
    )


def test_dialog_lists_every_pubchem_match(qtbot: QtBot, fetch: Fetch) -> None:
    dialog = ChemicalDialog(fetch)
    qtbot.addWidget(dialog)
    dialog.cas_edit.setText("12136-58-2")
    dialog.look_up()
    assert dialog.candidate_list.count() == 4
    dialog.candidate_list.setCurrentRow(1)  # the one that is Li2S
    assert dialog.formula_edit.text() == "Li2S"
    assert dialog.molar_mass_spin.value() == pytest.approx(46.0)
    chemical = dialog.chemical()
    assert chemical.molar_mass == pytest.approx(46.0 * G_PER_MOL)
    assert chemical.density is None  # PubChem has none for this compound
    assert chemical.pubchem_cid == 10290727


def test_dialog_rejects_a_bad_check_digit(qtbot: QtBot, fetch: Fetch) -> None:
    dialog = ChemicalDialog(fetch)
    qtbot.addWidget(dialog)
    dialog.cas_edit.setText("12136-58-3")
    dialog.look_up()
    assert dialog.candidate_list.count() == 0
    assert "not a valid CAS" in dialog.message.text()


def test_setup_from_catalogue_shows_the_filling(window: MainWindow) -> None:
    window.add_chemical(LI2S)
    window.add_chemical(P2S5)
    choose(window, "retsch-pm100", "50 ml")
    window.ball_diameter_spin.setValue(10.0)
    window.n_balls_spin.setValue(10)
    setup = window.project.setup
    assert setup is not None
    assert setup.jar_volume == pytest.approx(50e-6)
    assert setup.speed_range[1] == pytest.approx(650 * RPM)
    assert "Ball-to-powder ratio" in window.filling_label.text()
    assert "recommends 20 balls" in window.recommended_label.text()


def test_overfilled_setup_is_not_accepted(window: MainWindow) -> None:
    window.add_chemical(LI2S)
    window.add_chemical(P2S5)
    choose(window, "retsch-pm100", "50 ml")
    window.ball_diameter_spin.setValue(20.0)
    window.n_balls_spin.setValue(4)
    assert "not accepted" in window.filling_label.text()
    assert "at most 3 balls" in window.filling_label.text()


def test_suggest_record_and_suggest_again(window: MainWindow) -> None:
    choose(window, "retsch-pm100", "50 ml")
    window.max_time_spin.setValue(240)
    for conversion in (20.0, 55.0):
        window.suggest()
        assert "starting design" in window.suggestion_label.text()
        window.use_suggestion()
        window.exp_conversion_spin.setValue(conversion)
        window.record_experiment()
    assert window.exp_table.rowCount() == 2
    window.suggest()
    assert "Predicted conversion" in window.suggestion_label.text()
    suggestion = window.suggestion
    assert suggestion is not None
    assert suggestion.time <= 240 * MINUTE


def test_model_maps_follow_the_experiments(window: MainWindow) -> None:
    plot = window.model_plot
    assert "milling setup" in plot.message
    choose(window, "retsch-pm100", "50 ml")
    window.max_time_spin.setValue(240)
    assert plot.message.startswith("The model maps appear once 2 experiments")
    for speed, minutes, conversion in [(250, 60, 21.0), (500, 180, 62.0)]:
        window.exp_speed_spin.setValue(speed)
        window.exp_time_spin.setValue(minutes)
        window.exp_conversion_spin.setValue(conversion)
        window.record_experiment()
    assert plot.message == ""
    assert plot.shown is not None and plot.shown.suggestion is None
    assert len(plot.shown.observations) == 2

    window.suggest()
    assert plot.shown.suggestion == window.suggestion
    # A new experiment makes the suggestion out of date, so it is not drawn.
    window.exp_conversion_spin.setValue(40.0)
    window.record_experiment()
    assert plot.shown.suggestion is None
    assert len(plot.shown.observations) == 3


def test_hovering_names_the_experiment_or_the_prediction(window: MainWindow) -> None:
    choose(window, "retsch-pm100", "50 ml")
    window.max_time_spin.setValue(240)
    for speed, minutes, conversion in [(250, 60, 21.0), (500, 180, 62.0)]:
        window.exp_speed_spin.setValue(speed)
        window.exp_time_spin.setValue(minutes)
        window.exp_conversion_spin.setValue(conversion)
        window.record_experiment()
    plot = window.model_plot
    plot.canvas.draw()
    panel = plot.figure.axes[0]
    assert plot.hover_text(panel, 500, 180) == (
        "Experiment 2: 500 rpm, 180 min, 62 % conversion"
    )
    text = plot.hover_text(panel, 400, 30)
    assert text.startswith("400 rpm, 30 min\nPredicted conversion ")


def test_save_and_open_round_trip(window: MainWindow, tmp_path: Path) -> None:
    window.add_chemical(LI2S)
    choose(window, "fritsch-p7-premium", "45 ml")
    window.n_balls_spin.setValue(18)
    window.record_experiment()
    path = tmp_path / "project.json"
    window.save_to(path)
    assert not window.isWindowModified()

    saved = window.project
    window.open_path(path)
    assert window.project == saved
    assert window.mill_combo.currentData() == "fritsch-p7-premium"
    assert window.jar_combo.currentText() == "45 ml"
    assert window.n_balls_spin.value() == 18
    assert not window.isWindowModified()


def recent_menu_texts(window: MainWindow) -> list[str]:
    window.fill_recent_menu()
    return [a.text() for a in window.recent_menu.actions() if not a.isSeparator()]


def test_saved_and_opened_projects_are_listed_as_recent(
    window: MainWindow, tmp_path: Path
) -> None:
    assert recent_menu_texts(window) == ["No Recent Projects", "Clear Menu"]
    first, second = tmp_path / "first.json", tmp_path / "second.json"
    window.save_to(first)
    window.save_to(second)
    window.open_path(first)
    assert recent_projects() == [first.resolve(), second.resolve()]
    assert recent_menu_texts(window) == ["first.json", "second.json", "Clear Menu"]


def test_choosing_a_recent_project_opens_it(window: MainWindow, tmp_path: Path) -> None:
    window.add_chemical(LI2S)
    path = tmp_path / "li2s.json"
    window.save_to(path)
    window.new_project()
    assert window.project.chemicals == []
    window.fill_recent_menu()
    window.recent_menu.actions()[0].trigger()
    assert window.project.chemicals == [LI2S]
    assert window.path == path.resolve()


def test_a_missing_recent_project_is_removed(
    window: MainWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "gone.json"
    window.save_to(path)
    path.unlink()
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))
    window.open_recent(path.resolve())
    assert "no longer exists" in warnings[0]
    assert recent_projects() == []


def test_recent_list_is_capped_and_can_be_cleared(
    window: MainWindow, tmp_path: Path
) -> None:
    for i in range(MAX_RECENT + 3):
        window.save_to(tmp_path / f"p{i}.json")
    paths = recent_projects()
    assert len(paths) == MAX_RECENT
    assert paths[0].name == f"p{MAX_RECENT + 2}.json"
    window.fill_recent_menu()
    clear = [a for a in window.recent_menu.actions() if a.text() == "Clear Menu"]
    clear[0].trigger()
    assert recent_projects() == []
