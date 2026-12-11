"""The main window: chemicals and weighing, milling setup, experiments.

The window only collects input, calls the calculation modules and shows
their results. Values are shown in user units and stored in SI.
"""

import json
import re
from dataclasses import replace
from datetime import date
from pathlib import Path

from PySide6.QtCore import QLocale, QSettings, Qt
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from milling_doe.ball_to_powder import OverfilledJarError
from milling_doe.catalogue import Catalogue, Jar, Mill, load_catalogue
from milling_doe.composition import FormulaError
from milling_doe.gui.chemical_dialog import ChemicalDialog
from milling_doe.gui.model_plot import ModelPlot
from milling_doe.gui.units import (
    G_PER_CM3,
    G_PER_MOL,
    GRAM,
    MINUTE,
    ML,
    MM,
    PERCENT,
    RPM,
)
from milling_doe.optimiser import Observation, Suggestion, suggest_next
from milling_doe.project import Chemical, MillingSetup, Project, ProjectError
from milling_doe.pubchem import Fetch, urllib_fetch

CUSTOM = "Custom"


class MainWindow(QMainWindow):
    """One window per project."""

    def __init__(
        self,
        project: Project | None = None,
        fetch: Fetch = urllib_fetch,
        catalogue: Catalogue | None = None,
    ) -> None:
        super().__init__()
        self.project = project if project is not None else Project("Untitled")
        self.path: Path | None = None
        self.suggestion: Suggestion | None = None
        self._suggestion_key: object = None
        self._fetch = fetch
        self._catalogue = catalogue if catalogue is not None else load_catalogue()
        self._loading = False

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._chemicals_tab(), "Chemicals")
        self.tabs.addTab(self._setup_tab(), "Milling Setup")
        self.tabs.addTab(self._experiments_tab(), "Experiments")
        self.setCentralWidget(self.tabs)
        self._menus()
        self.resize(1200, 720)
        self.show_project()

    # ── Menus and files ──────────────────────────────────────────────────

    def _menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        for text, key, slot in [
            ("&New", QKeySequence.StandardKey.New, self.new_project),
            ("&Open…", QKeySequence.StandardKey.Open, self.open_dialog),
            ("&Save", QKeySequence.StandardKey.Save, self.save),
            ("Save &As…", QKeySequence.StandardKey.SaveAs, self.save_as_dialog),
        ]:
            action = QAction(text, self)
            action.setShortcut(key)
            action.triggered.connect(slot)
            file_menu.addAction(action)
            if slot == self.open_dialog:
                self.recent_menu = file_menu.addMenu("Open &Recent")
                self.recent_menu.aboutToShow.connect(self.fill_recent_menu)
                self.fill_recent_menu()
        file_menu.addSeparator()
        quit_action = QAction("&Quit", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.setMenuRole(QAction.MenuRole.QuitRole)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

    def new_project(self) -> None:
        if self._discard_ok():
            self.project = Project("Untitled")
            self.path = None
            self.show_project()

    def open_dialog(self) -> None:
        if not self._discard_ok():
            return
        name, _ = QFileDialog.getOpenFileName(
            self, "Open Project", "", "Milling projects (*.json)"
        )
        if name:
            self.open_path(Path(name))

    def open_path(self, path: Path) -> None:
        try:
            self.project = Project.load(path)
        except (OSError, ProjectError) as error:
            QMessageBox.warning(self, "Cannot Open Project", str(error))
            return
        self.path = path
        _remember(path)
        self.show_project()

    def fill_recent_menu(self) -> None:
        """List the recently opened or saved projects, newest first."""
        self.recent_menu.clear()
        paths = recent_projects()
        for path in paths:
            action = self.recent_menu.addAction(path.name)
            action.setToolTip(str(path))
            action.setStatusTip(str(path))
            action.triggered.connect(lambda _=False, p=path: self.open_recent(p))
        if not paths:
            self.recent_menu.addAction("No Recent Projects").setEnabled(False)
        self.recent_menu.addSeparator()
        clear = self.recent_menu.addAction("Clear Menu")
        clear.setEnabled(bool(paths))
        clear.triggered.connect(_forget_all)

    def open_recent(self, path: Path) -> None:
        if not self._discard_ok():
            return
        if not path.is_file():
            QMessageBox.warning(
                self,
                "Cannot Open Project",
                f"{path} no longer exists. It has been removed from the list.",
            )
            _forget(path)
            return
        self.open_path(path)

    def save(self) -> None:
        if self.path is None:
            self.save_as_dialog()
        else:
            self.save_to(self.path)

    def save_as_dialog(self) -> None:
        name, _ = QFileDialog.getSaveFileName(
            self,
            "Save Project",
            f"{self.project.name}.json",
            "Milling projects (*.json)",
        )
        if name:
            self.save_to(Path(name))

    def save_to(self, path: Path) -> None:
        try:
            self.project.save(path)
        except OSError as error:
            QMessageBox.warning(self, "Cannot Save Project", str(error))
            return
        self.path = path
        _remember(path)
        self.setWindowModified(False)

    def _discard_ok(self) -> bool:
        if not self.isWindowModified():
            return True
        answer = QMessageBox.question(
            self,
            "Unsaved Changes",
            "This project has unsaved changes. Discard them?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Discard

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt API name)
        if self._discard_ok():
            event.accept()
        else:
            event.ignore()

    def _changed(self) -> None:
        if not self._loading:
            self.setWindowModified(True)

    def show_project(self) -> None:
        """Show every value of ``self.project`` in the widgets."""
        self._loading = True
        p = self.project
        self.name_edit.setText(p.name)
        self.mass_spin.setValue(p.final_mass / GRAM)
        self.max_time_spin.setValue(p.max_time / MINUTE)
        self._show_setup(p.setup)
        low, high = self.speed_min_spin.value(), self.speed_max_spin.value()
        self.exp_speed_spin.setValue((low + high) / 2)
        self.exp_time_spin.setValue(60.0)
        self._loading = False
        self.suggestion = None
        self.suggestion_label.setText("")
        self.use_suggestion_button.setEnabled(False)
        self.refresh()
        self.setWindowModified(False)

    def refresh(self) -> None:
        """Recompute and show everything that depends on the project."""
        self.setWindowTitle(f"{self.project.name or 'Untitled'}[*] — Milling DOE")
        self._fill_chemicals_table()
        self._show_filling()
        self._fill_experiments_table()

    # ── Chemicals tab ────────────────────────────────────────────────────

    def _chemicals_tab(self) -> QWidget:
        self.name_edit = QLineEdit()
        self.name_edit.textEdited.connect(self._project_fields_edited)
        self.mass_spin = _spin(0.001, 1e4, 3, " g")
        self.mass_spin.valueChanged.connect(self._project_fields_edited)
        self.max_time_spin = _spin(1.0, 1e5, 1, " min")
        self.max_time_spin.valueChanged.connect(self._project_fields_edited)
        form = QFormLayout()
        form.addRow("Project name:", self.name_edit)
        form.addRow("Final batch mass:", self.mass_spin)
        form.addRow("Longest milling time to try:", self.max_time_spin)

        self.chem_table = QTableWidget(0, 7)
        self.chem_table.setHorizontalHeaderLabels(
            [
                "CAS",
                "Name",
                "Formula",
                "Molar mass (g/mol)",
                "Density (g/cm³)",
                "Molar amount",
                "Weigh (g)",
            ]
        )
        self.chem_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.chem_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.chem_table.itemChanged.connect(self._chemical_cell_edited)

        add = QPushButton("Add Chemical…")
        add.clicked.connect(self.add_chemical_dialog)
        remove = QPushButton("Remove")
        remove.clicked.connect(self.remove_chemical)
        buttons = QHBoxLayout()
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch()

        self.weighing_message = QLabel()
        self.weighing_message.setWordWrap(True)

        self.product_formula_label = QLabel()
        self.product_formula_label.setTextFormat(Qt.TextFormat.RichText)
        self.product_formula_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        font = self.product_formula_label.font()
        font.setPointSizeF(font.pointSizeF() * 1.4)
        self.product_formula_label.setFont(font)
        self.product_atoms_label = QLabel()
        self.product_atoms_label.setWordWrap(True)
        product = QGroupBox("Final Product")
        product_layout = QVBoxLayout(product)
        product_layout.addWidget(self.product_formula_label)
        product_layout.addWidget(self.product_atoms_label)

        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.addLayout(form)
        layout.addWidget(self.chem_table)
        layout.addLayout(buttons)
        layout.addWidget(self.weighing_message)
        layout.addWidget(product)
        return tab

    def _project_fields_edited(self) -> None:
        if self._loading:
            return
        self.project.name = self.name_edit.text()
        self.project.final_mass = self.mass_spin.value() * GRAM
        self.project.max_time = self.max_time_spin.value() * MINUTE
        self._changed()
        self.refresh()

    def add_chemical_dialog(self) -> None:
        dialog = ChemicalDialog(self._fetch, self)
        if dialog.exec():
            self.add_chemical(dialog.chemical())

    def add_chemical(self, chemical: Chemical) -> None:
        self.project.chemicals.append(chemical)
        self._changed()
        self.refresh()

    def remove_chemical(self) -> None:
        row = self.chem_table.currentRow()
        if 0 <= row < len(self.project.chemicals):
            del self.project.chemicals[row]
            self._changed()
            self.refresh()

    def _fill_chemicals_table(self) -> None:
        self._loading = True
        chemicals = self.project.chemicals
        self.chem_table.setRowCount(len(chemicals))
        try:
            masses = list(self.project.masses()) if chemicals else []
            self.weighing_message.setText("" if chemicals else "Add the precursors.")
        except ValueError as error:
            masses = []
            self.weighing_message.setText(str(error))
        for row, c in enumerate(chemicals):
            density = "" if c.density is None else _num(c.density / G_PER_CM3)
            weigh = _num(masses[row] / GRAM, 4) if masses else ""
            cells = [
                c.cas,
                c.name,
                c.formula,
                _num(c.molar_mass / G_PER_MOL),
                density,
                _num(c.amount),
                weigh,
            ]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if col not in (3, 4, 5):  # only numbers are edited in place
                    item.setFlags(item.flags() & ~_EDITABLE)
                self.chem_table.setItem(row, col, item)
        self._loading = False
        self._show_product()

    def _show_product(self) -> None:
        if not self.project.chemicals:
            self.product_formula_label.setText("—")
            self.product_atoms_label.setText("Add the precursors.")
            return
        try:
            c = self.project.composition()
        except ValueError as error:  # FormulaError, or a bad amount
            self.product_formula_label.setText("—")
            reason = str(error)
            if isinstance(error, FormulaError):
                reason = f"Cannot work out the product: {reason}"
            self.product_atoms_label.setText(reason[:1].upper() + reason[1:] + ".")
            return
        self.product_formula_label.setText(_subscripts(c.formula))
        atoms = ", ".join(
            f"{el} {_pct(fraction)}" for el, fraction in c.atom_fractions.items()
        )
        self.product_atoms_label.setText(
            f"Atoms: {atoms}. Assumes every precursor atom ends up in the product."
        )

    def _chemical_cell_edited(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        row, col = item.row(), item.column()
        old = self.project.chemicals[row]
        text = item.text().strip()
        try:
            value = _parse(text) if text else None
            if value is not None and value <= 0:
                raise ValueError
        except ValueError:
            self.weighing_message.setText("Enter a positive number.")
            self.refresh()
            return
        if col == 3 and value is not None:
            new = replace(old, molar_mass=value * G_PER_MOL)
        elif col == 4:
            density = None if value is None else value * G_PER_CM3
            new = replace(old, density=density)
        elif col == 5 and value is not None:
            new = replace(old, amount=value)
        else:
            self.refresh()
            return
        self.project.chemicals[row] = new
        self._changed()
        self.refresh()

    # ── Milling setup tab ────────────────────────────────────────────────

    def _setup_tab(self) -> QWidget:
        self.mill_combo = QComboBox()
        for mill in self._catalogue.mills:
            self.mill_combo.addItem(f"{mill.supplier} {mill.model}", mill.id)
        self.mill_combo.addItem(CUSTOM, None)
        self.mill_combo.currentIndexChanged.connect(self._mill_chosen)

        self.jar_combo = QComboBox()
        self.jar_combo.currentIndexChanged.connect(self._jar_chosen)
        self.jar_material_combo = QComboBox()
        self.jar_material_combo.setEditable(True)
        self.jar_material_combo.currentTextChanged.connect(self._setup_edited)
        self.jar_material_combo.currentIndexChanged.connect(self._match_balls_to_jar)
        self.ball_material_combo = QComboBox()
        self.ball_material_combo.setEditable(True)
        self.ball_material_combo.currentTextChanged.connect(self._ball_material_chosen)

        self.speed_min_spin = _spin(1.0, 5000.0, 0, " rpm")
        self.speed_max_spin = _spin(1.0, 5000.0, 0, " rpm")
        self.jar_volume_spin = _spin(1.0, 5000.0, 1, " ml")
        self.ball_density_spin = _spin(0.0, 30.0, 3, " g/cm³")
        self.ball_density_spin.setSpecialValueText("enter it")
        self.ball_diameter_spin = _spin(0.1, 100.0, 1, " mm")
        self.ball_diameter_spin.setValue(10.0)
        self.n_balls_spin = QSpinBox()
        self.n_balls_spin.setRange(1, 100_000)
        self.n_balls_spin.setValue(10)
        for spin in (
            self.speed_min_spin,
            self.speed_max_spin,
            self.jar_volume_spin,
            self.ball_density_spin,
            self.ball_diameter_spin,
        ):
            spin.valueChanged.connect(self._setup_edited)
        self.n_balls_spin.valueChanged.connect(self._setup_edited)

        self.recommended_label = QLabel()
        self.recommended_label.setWordWrap(True)
        self.filling_label = QLabel()
        self.filling_label.setWordWrap(True)

        form = QFormLayout()
        form.addRow("Mill:", self.mill_combo)
        form.addRow("Sun-wheel speed from:", self.speed_min_spin)
        form.addRow("to:", self.speed_max_spin)
        form.addRow("Jar:", self.jar_combo)
        form.addRow("Jar volume:", self.jar_volume_spin)
        form.addRow("Jar material:", self.jar_material_combo)
        form.addRow("Ball material:", self.ball_material_combo)
        form.addRow("Ball density:", self.ball_density_spin)
        form.addRow("Ball diameter:", self.ball_diameter_spin)
        form.addRow("Number of balls:", self.n_balls_spin)
        form.addRow("", self.recommended_label)

        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.addLayout(form)
        layout.addWidget(self.filling_label)
        layout.addStretch()
        return tab

    def _mill(self) -> Mill | None:
        mill_id = self.mill_combo.currentData()
        return None if mill_id is None else self._catalogue.mill(str(mill_id))

    def _jar(self) -> Jar | None:
        jar_id = self.jar_combo.currentData()
        return next((j for j in self._catalogue.jars if j.id == jar_id), None)

    def _mill_chosen(self) -> None:
        mill = self._mill()
        was_loading, self._loading = self._loading, True
        self.jar_combo.clear()
        custom = mill is None
        for spin in (self.speed_min_spin, self.speed_max_spin, self.jar_volume_spin):
            spin.setReadOnly(not custom)
        if mill is not None:
            low, high = mill.sun_speed_range
            self.speed_min_spin.setValue(low / RPM)
            self.speed_max_spin.setValue(high / RPM)
            for jar in self._catalogue.jars_for(mill):
                self.jar_combo.addItem(f"{jar.nominal_volume / ML:g} ml", jar.id)
            self.ball_material_combo.clear()
            for ball in self._catalogue.ball_materials:
                if ball.supplier == mill.supplier:
                    label = _label(ball.material)
                    self.ball_material_combo.addItem(label, ball.material)
        else:
            self.jar_combo.addItem(CUSTOM, None)
        self._loading = was_loading
        self._jar_chosen()

    def _jar_chosen(self) -> None:
        jar = self._jar()
        was_loading, self._loading = self._loading, True
        self.jar_material_combo.clear()
        if jar is not None:
            self.jar_volume_spin.setValue(jar.nominal_volume / ML)
            for material in jar.materials:
                self.jar_material_combo.addItem(_label(material), material)
        self._loading = was_loading
        self._match_balls_to_jar()
        self._ball_material_chosen()

    def _match_balls_to_jar(self) -> None:
        """Pick balls of the jar's material, as the suppliers advise."""
        index = self.ball_material_combo.findData(self.jar_material_combo.currentData())
        if index >= 0:
            self.ball_material_combo.setCurrentIndex(index)

    def _ball_material_chosen(self) -> None:
        mill = self._mill()
        material = self.ball_material_combo.currentData()
        if mill is not None and material is not None and not self._loading:
            try:
                density = self._catalogue.ball_density(mill.supplier, str(material))
                self._loading = True
                self.ball_density_spin.setValue(density / G_PER_CM3)
            except KeyError:
                pass
            finally:
                self._loading = False
        self._setup_edited()

    def _setup_edited(self) -> None:
        if self._loading:
            return
        self.project.setup = self._setup_from_widgets()
        self._changed()
        self._show_filling()

    def _setup_from_widgets(self) -> MillingSetup | None:
        if self.ball_density_spin.value() <= 0:
            return None
        if self.speed_min_spin.value() >= self.speed_max_spin.value():
            return None
        mill, jar = self._mill(), self._jar()
        ball_material = self.ball_material_combo.currentData()
        return MillingSetup(
            mill_name=self.mill_combo.currentText(),
            speed_range=(
                self.speed_min_spin.value() * RPM,
                self.speed_max_spin.value() * RPM,
            ),
            jar_volume=self.jar_volume_spin.value() * ML,
            jar_material=str(
                self.jar_material_combo.currentData()
                or self.jar_material_combo.currentText()
            ),
            ball_material=str(ball_material or self.ball_material_combo.currentText()),
            ball_density=self.ball_density_spin.value() * G_PER_CM3,
            ball_diameter=self.ball_diameter_spin.value() * MM,
            n_balls=self.n_balls_spin.value(),
            mill_id=None if mill is None else mill.id,
            jar_id=None if jar is None else jar.id,
        )

    def _show_setup(self, setup: MillingSetup | None) -> None:
        """Set the setup widgets from a saved setup (or the first mill)."""
        index = self.mill_combo.findData(None if setup is None else setup.mill_id)
        if setup is None:
            index = 0
        self.mill_combo.setCurrentIndex(index)
        self._mill_chosen()
        if setup is None:
            return
        jar_index = self.jar_combo.findData(setup.jar_id)
        if jar_index >= 0:
            self.jar_combo.setCurrentIndex(jar_index)
            self._jar_chosen()
        for combo, value in [
            (self.jar_material_combo, setup.jar_material),
            (self.ball_material_combo, setup.ball_material),
        ]:
            i = combo.findData(value)
            if i >= 0:
                combo.setCurrentIndex(i)
            else:
                combo.setEditText(value)
        self.speed_min_spin.setValue(setup.speed_range[0] / RPM)
        self.speed_max_spin.setValue(setup.speed_range[1] / RPM)
        self.jar_volume_spin.setValue(setup.jar_volume / ML)
        self.ball_density_spin.setValue(setup.ball_density / G_PER_CM3)
        self.ball_diameter_spin.setValue(setup.ball_diameter / MM)
        self.n_balls_spin.setValue(setup.n_balls)

    def _show_filling(self) -> None:
        jar = self._jar()
        diameter = self.ball_diameter_spin.value()
        charge = (
            None
            if jar is None
            else next(
                (c for c in jar.ball_charge if abs(c.diameter / MM - diameter) < 1e-6),
                None,
            )
        )
        if charge is not None:
            low, high = charge.count_range
            count = f"{low}" if low == high else f"{low}–{high}"
            self.recommended_label.setText(
                f"Supplier recommends {count} balls of {diameter:g} mm for this jar."
            )
        else:
            self.recommended_label.setText("")

        if self.project.setup is None:
            self.filling_label.setText("Enter the ball density and a speed range.")
            return
        try:
            f = self.project.filling()
        except OverfilledJarError as error:
            self.filling_label.setText(f"⚠︎ Setup not accepted: {error}")
            return
        except ProjectError as error:
            self.filling_label.setText(str(error).capitalize() + ".")
            return
        self.filling_label.setText(
            f"Ball mass: {_num(f.ball_mass / GRAM, 2)} g\n"
            f"Ball-to-powder ratio: {_num(f.gravimetric_ratio, 2)} by mass, "
            f"{_num(f.volumetric_ratio, 2)} by volume\n"
            f"Jar filling: balls {_pct(f.ball_filling)}, "
            f"powder {_pct(f.powder_filling)}, total {_pct(f.total_filling)} "
            f"(limit {_pct(1 / 3)})"
        )

    # ── Experiments tab ──────────────────────────────────────────────────

    def _experiments_tab(self) -> QWidget:
        self.exp_table = QTableWidget(0, 5)
        self.exp_table.setHorizontalHeaderLabels(
            ["Speed (rpm)", "Time (min)", "Conversion (%)", "Date", "Notes"]
        )
        header = self.exp_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.exp_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.exp_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)

        self.exp_speed_spin = _spin(1.0, 5000.0, 0, " rpm")
        self.exp_time_spin = _spin(0.1, 1e5, 1, " min")
        self.exp_conversion_spin = _spin(0.0, 100.0, 1, " %")
        self.exp_notes_edit = QLineEdit()
        record = QPushButton("Record Experiment")
        record.clicked.connect(self.record_experiment)
        remove = QPushButton("Remove")
        remove.clicked.connect(self.remove_experiment)
        form = QFormLayout()
        form.addRow("Speed:", self.exp_speed_spin)
        form.addRow("Milling time:", self.exp_time_spin)
        form.addRow("Conversion:", self.exp_conversion_spin)
        form.addRow("Notes:", self.exp_notes_edit)
        record_row = QHBoxLayout()
        record_row.addWidget(record)
        record_row.addWidget(remove)
        record_row.addStretch()

        suggest = QPushButton("Suggest Next Experiment")
        suggest.setDefault(True)
        suggest.clicked.connect(self.suggest)
        self.use_suggestion_button = QPushButton("Use Suggestion")
        self.use_suggestion_button.setEnabled(False)
        self.use_suggestion_button.clicked.connect(self.use_suggestion)
        self.suggestion_label = QLabel()
        self.suggestion_label.setWordWrap(True)
        suggest_row = QHBoxLayout()
        suggest_row.addWidget(suggest)
        suggest_row.addWidget(self.use_suggestion_button)
        suggest_row.addStretch()
        self.experiment_message = QLabel()
        self.experiment_message.setWordWrap(True)

        controls = QWidget()
        layout = QVBoxLayout(controls)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.exp_table, stretch=1)
        layout.addLayout(form)
        layout.addLayout(record_row)
        layout.addWidget(self.experiment_message)
        layout.addLayout(suggest_row)
        layout.addWidget(self.suggestion_label)

        self.model_plot = ModelPlot()
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(controls)
        splitter.addWidget(self.model_plot)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([520, 680])
        tab = QWidget()
        QVBoxLayout(tab).addWidget(splitter)
        return tab

    def _model_key(self) -> object:
        setup = self.project.setup
        return (
            tuple((e.speed, e.time, e.conversion) for e in self.project.experiments),
            None if setup is None else setup.speed_range,
            self.project.max_time,
        )

    def _show_model(self) -> None:
        setup = self.project.setup
        current = self._suggestion_key == self._model_key()
        self.model_plot.show_model(
            [
                Observation(e.speed, e.time, e.conversion)
                for e in self.project.experiments
            ],
            None if setup is None else setup.speed_range,
            self.project.max_time,
            self.suggestion if current else None,
        )

    def _fill_experiments_table(self) -> None:
        experiments = self.project.experiments
        self.exp_table.setRowCount(len(experiments))
        for row, e in enumerate(experiments):
            cells = [
                _num(e.speed / RPM, 0),
                _num(e.time / MINUTE),
                _num(e.conversion / PERCENT),
                e.date,
                e.notes,
            ]
            for col, text in enumerate(cells):
                self.exp_table.setItem(row, col, QTableWidgetItem(text))
        self._show_model()

    def record_experiment(self) -> None:
        try:
            self.project.add_experiment(
                self.exp_speed_spin.value() * RPM,
                self.exp_time_spin.value() * MINUTE,
                self.exp_conversion_spin.value() * PERCENT,
                date.today().isoformat(),
                self.exp_notes_edit.text().strip(),
            )
        except ProjectError as error:
            self.experiment_message.setText(str(error).capitalize() + ".")
            return
        self.experiment_message.setText("")
        self.exp_notes_edit.clear()
        self._changed()
        self.refresh()

    def remove_experiment(self) -> None:
        row = self.exp_table.currentRow()
        if 0 <= row < len(self.project.experiments):
            del self.project.experiments[row]
            self._changed()
            self.refresh()

    def suggest(self) -> None:
        setup = self.project.setup
        if setup is None:
            self.suggestion_label.setText("Choose a milling setup first.")
            return
        observations = [
            Observation(e.speed, e.time, e.conversion) for e in self.project.experiments
        ]
        try:
            s = suggest_next(observations, setup.speed_range, self.project.max_time)
        except ValueError as error:
            self.suggestion_label.setText(str(error).capitalize() + ".")
            return
        self.suggestion = s
        self._suggestion_key = self._model_key()
        self._show_model()
        text = f"Next: {_num(s.speed / RPM, 0)} rpm for {_num(s.time / MINUTE, 0)} min"
        if s.predicted_conversion is None or s.uncertainty is None:
            text += " (starting design: no prediction yet)."
        else:
            text += (
                f". Predicted conversion {_pct(s.predicted_conversion, 0)} "
                f"± {_pct(s.uncertainty, 0)}."
            )
        self.suggestion_label.setText(text)
        self.use_suggestion_button.setEnabled(True)

    def use_suggestion(self) -> None:
        """Copy the suggestion into the form, where the user can still edit it."""
        if self.suggestion is not None:
            self.exp_speed_spin.setValue(self.suggestion.speed / RPM)
            self.exp_time_spin.setValue(self.suggestion.time / MINUTE)


_EDITABLE = Qt.ItemFlag.ItemIsEditable

MAX_RECENT = 10
_RECENT_KEY = "recent_projects"


def _settings() -> QSettings:
    """The app's stored preferences (on macOS, a file in ~/Library/Preferences)."""
    return QSettings(
        QSettings.defaultFormat(),
        QSettings.Scope.UserScope,
        "Milling DOE",
        "Milling DOE",
    )


def recent_projects() -> list[Path]:
    """Recently opened or saved project files, newest first."""
    try:
        stored = json.loads(str(_settings().value(_RECENT_KEY, "[]")))
    except json.JSONDecodeError:
        return []
    if not isinstance(stored, list):
        return []
    return [Path(p) for p in stored if isinstance(p, str)]


def _store_recent(paths: list[Path]) -> None:
    _settings().setValue(_RECENT_KEY, json.dumps([str(p) for p in paths[:MAX_RECENT]]))


def _remember(path: Path) -> None:
    path = path.resolve()
    _store_recent([path] + [p for p in recent_projects() if p != path])


def _forget(path: Path) -> None:
    _store_recent([p for p in recent_projects() if p != path])


def _forget_all() -> None:
    _store_recent([])


def _num(value: float, decimals: int | None = None) -> str:
    """A number in the user's locale, like the spin boxes show it."""
    # Formatted in Python with the locale's decimal separator swapped in:
    # QLocale.toString's signature differs between PySide6 versions.
    text = f"{value:.6g}" if decimals is None else f"{value:.{decimals}f}"
    return text.replace(".", QLocale().decimalPoint())


def _pct(fraction: float, decimals: int = 1) -> str:
    return f"{_num(fraction / PERCENT, decimals)}\u00a0%"  # no break before %


def _parse(text: str) -> float:
    """A number typed in the user's locale (or with a decimal point)."""
    value, ok = QLocale().toDouble(text)
    if not ok:
        value, ok = QLocale.c().toDouble(text)
    if not ok:
        raise ValueError(f"{text!r} is not a number")
    return value


def _subscripts(formula: str) -> str:
    """Rich text with the counts in a formula as subscripts: Li<sub>3</sub>PS…"""
    counts = re.sub(r"(\d+(?:\.\d+)?)", r"<sub>\1</sub>", formula)
    return counts.replace(".", QLocale().decimalPoint())


def _label(material: str) -> str:
    return material.replace("_", " ").capitalize()


def _spin(low: float, high: float, decimals: int, suffix: str) -> QDoubleSpinBox:
    spin = QDoubleSpinBox()
    spin.setRange(low, high)
    spin.setDecimals(decimals)
    spin.setSuffix(suffix)
    return spin
