# CLAUDE.md

Keep this short: only what should shape decisions in every session. Add a line
whenever the agent gets something wrong twice.

## Project
Milling_DOE: a desktop GUI for planning ball-milling experiments and suggesting
better milling conditions by design of experiments, from the user's results.
The full spec is docs/spec.qmd; theory and validation are in docs/.
Priorities: correctness first, then usability, then speed.

## Architecture
- Calculations (stoichiometry, ball-to-powder ratio, DOE) are plain functions
  in the package under src/, with no GUI imports. The GUI only calls them.
- GUI: PySide6 (Qt) desktop app with a native macOS look: native style,
  system font, light/dark mode from the system, no custom stylesheets.
- DOE: Bayesian optimisation with BoTorch (Gaussian process, expected
  improvement) over sun-wheel speed and milling time only. 2 starting
  experiments from a Latin hypercube; zero milling time means zero conversion.
- Mill/jar catalogue: src/milling_doe/data/planetary_mills.json, read by
  catalogue.py. Planetary mills from Retsch and Fritsch only, for now. Only
  values read verbatim from a supplier page, each citing that page. Leave out
  anything seen only in a summary, inferred, or remembered.
- Jar filling: balls plus powder (solid volumes) must not exceed 1/3 of the
  jar volume.
- Projects are saved as JSON.
- Chemical data comes from PubChem online. Tests never touch the network: mock it.

## Done means
- `pixi run check` passes (ruff, mypy, pytest)
- `pixi run docs` renders without errors
- New behaviour has a test; new physics has a validation document in docs/validation/

## Conventions
- SI units inside the code (kg, m, s, rad/s). Convert to/from user units
  (g, mm, rpm, min, %) only at the GUI and file boundary.
- Conversion is stored as a fraction 0–1. Composition is in mole fractions.
- Type-annotate all functions
- One commit per logical change; the message says why
- Add dependencies with `pixi add --pypi <package>` so they go in pyproject.toml.
  Exception: botorch comes from conda-forge (`pixi add`), because PyPI has no
  PyTorch for Intel Macs; it is also listed in `[project]`. Use matplotlib-base,
  not matplotlib, which would pull in a second, untyped PySide6.

## Never
- Tune a constant or tolerance to make a test pass. Stop and report the discrepancy.
- Skip, delete or weaken a failing test
- Silence a ruff or mypy error with an ignore comment without saying why

## Stop and ask
- After three failed attempts at the same fix
- If the spec in docs/ looks wrong or incomplete
- Before changing a public function's signature
