"""Dialog for adding a chemical, by PubChem lookup or by hand."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from milling_doe.gui.units import G_PER_CM3, G_PER_MOL
from milling_doe.project import Chemical
from milling_doe.pubchem import (
    Candidate,
    Fetch,
    PubChemError,
    find_compounds,
    find_densities,
    is_valid_cas,
)


class ChemicalDialog(QDialog):
    """Look up a CAS number in PubChem, pick the right compound, and confirm
    or correct every value before the chemical is added."""

    def __init__(self, fetch: Fetch, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Chemical")
        self._fetch = fetch
        self._candidates: list[Candidate] = []
        self._cid: int | None = None

        self.cas_edit = QLineEdit()
        self.cas_edit.setPlaceholderText("e.g. 12136-58-2")
        self.lookup_button = QPushButton("Look Up in PubChem")
        self.lookup_button.clicked.connect(self.look_up)
        cas_row = QHBoxLayout()
        cas_row.addWidget(self.cas_edit)
        cas_row.addWidget(self.lookup_button)

        self.message = QLabel()
        self.message.setWordWrap(True)

        self.candidate_list = QListWidget()
        self.candidate_list.setMinimumHeight(110)
        self.candidate_list.currentRowChanged.connect(self.choose_candidate)

        self.name_edit = QLineEdit()
        self.formula_edit = QLineEdit()
        self.molar_mass_spin = _spin(0.0, 1e5, 3, " g/mol")
        self.density_spin = _spin(0.0, 30.0, 3, " g/cm³")
        self.density_spin.setSpecialValueText("unknown")
        self.density_choice = QComboBox()
        self.density_choice.setEnabled(False)
        self.density_choice.currentIndexChanged.connect(self._use_density)
        self.amount_spin = _spin(0.0, 1e6, 3, "")
        self.amount_spin.setValue(1.0)

        form = QFormLayout()
        form.addRow("CAS number:", cas_row)
        form.addRow("", self.message)
        form.addRow("PubChem matches:", self.candidate_list)
        form.addRow("Name:", self.name_edit)
        form.addRow("Formula:", self.formula_edit)
        form.addRow("Molar mass:", self.molar_mass_spin)
        form.addRow("Density:", self.density_spin)
        form.addRow("PubChem density:", self.density_choice)
        form.addRow("Relative molar amount:", self.amount_spin)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def look_up(self) -> None:
        """Search PubChem for the CAS number and list every match."""
        cas = self.cas_edit.text().strip()
        self.candidate_list.clear()
        self._candidates = []
        if not is_valid_cas(cas):
            self.message.setText("This is not a valid CAS number.")
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._candidates = find_compounds(cas, self._fetch)
        except PubChemError as error:
            self.message.setText(f"{error}. Enter the values by hand.")
            return
        finally:
            QApplication.restoreOverrideCursor()
        if not self._candidates:
            self.message.setText(
                "PubChem has no compound for this CAS number. Enter the values by hand."
            )
            return
        for c in self._candidates:
            mass = c.molar_mass / G_PER_MOL
            self.candidate_list.addItem(f"{c.formula}  —  {c.title}  ({mass:g} g/mol)")
        self.message.setText(
            f"{len(self._candidates)} PubChem compounds match. Pick the one "
            "you mean: check the formula."
        )

    def choose_candidate(self, row: int) -> None:
        """Fill the fields from the chosen PubChem compound."""
        if not 0 <= row < len(self._candidates):
            return
        candidate = self._candidates[row]
        self._cid = candidate.cid
        self.name_edit.setText(candidate.title)
        self.formula_edit.setText(candidate.formula)
        self.molar_mass_spin.setValue(candidate.molar_mass / G_PER_MOL)
        self.density_choice.clear()
        self.density_spin.setValue(0.0)
        try:
            suggestions = find_densities(candidate.cid, self._fetch)
        except PubChemError:
            suggestions = []
        self.density_choice.setEnabled(bool(suggestions))
        if not suggestions:
            self.density_choice.addItem("none in PubChem: enter it")
        for s in suggestions:
            self.density_choice.addItem(s.source_text, s.density)

    def _use_density(self, index: int) -> None:
        density = self.density_choice.itemData(index)
        if isinstance(density, float):
            self.density_spin.setValue(density / G_PER_CM3)

    def _accept_if_valid(self) -> None:
        cas = self.cas_edit.text().strip()
        if cas and not is_valid_cas(cas):
            self.message.setText("This is not a valid CAS number.")
        elif not self.name_edit.text().strip():
            self.message.setText("Enter a name.")
        elif self.molar_mass_spin.value() <= 0:
            self.message.setText("Enter the molar mass.")
        elif self.amount_spin.value() <= 0:
            self.message.setText("The relative molar amount must be positive.")
        else:
            self.accept()

    def chemical(self) -> Chemical:
        """The chemical as entered."""
        density = self.density_spin.value()
        return Chemical(
            cas=self.cas_edit.text().strip(),
            name=self.name_edit.text().strip(),
            formula=self.formula_edit.text().strip(),
            molar_mass=self.molar_mass_spin.value() * G_PER_MOL,
            amount=self.amount_spin.value(),
            density=density * G_PER_CM3 if density > 0 else None,
            pubchem_cid=self._cid,
        )


def _spin(low: float, high: float, decimals: int, suffix: str) -> QDoubleSpinBox:
    spin = QDoubleSpinBox()
    spin.setRange(low, high)
    spin.setDecimals(decimals)
    spin.setSuffix(suffix)
    return spin
