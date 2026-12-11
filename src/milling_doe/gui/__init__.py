"""Desktop GUI (PySide6). It only collects input and shows results; every
calculation lives in the rest of the package."""

# On Linux, Qt and matplotlib both draw text with FreeType. Qt from PyPI would
# load the system's older copy, which matplotlib's conda-forge build then also
# gets and cannot render with ("raster overflow"). Loading matplotlib's copy
# before Qt starts makes both use it. Harmless on macOS, where Qt uses CoreText.
import matplotlib.ft2font  # noqa: F401  (imported for its side effect)
