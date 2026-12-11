# Milling_DOE

A desktop program for planning ball-milling experiments and finding better
milling conditions from your own results.

You set up a project for one material system: the precursors (by CAS number),
the target composition and the batch mass. You pick your planetary mill, jar
and balls. The program tells you how much of each powder to weigh and checks
the ball-to-powder ratio and jar filling. After each experiment you record the
milling speed, milling time and conversion, and the program suggests the speed
and time to try next by Bayesian optimisation.

> **Status: first working version.** Everything in the spec is implemented and
> tested, but the program has not yet been used on real experiments.
>
> **Known limits**
>
> - **PubChem lookup.** One CAS number often gives several compounds (ions,
>   hydrates, dimers such as P₄S₁₀ for P₂S₅), so you pick the right one by its
>   formula. Molar masses are rounded to about four significant figures (Li₂S:
>   46.0 g/mol), which can shift a 1 g weighing by a few tenths of a
>   milligram; type the exact value if that matters. Densities are often
>   missing and must be entered by hand. The window freezes for a moment
>   while PubChem answers.
> - **Jar filling.** Balls plus powder may fill at most 1/3 of the jar, counted
>   as solid volume. This refuses the suppliers' largest batches: Retsch allows
>   up to 220 ml of sample in a 500 ml jar.
> - **Catalogue.** Only Retsch and Fritsch planetary mills. Values that could
>   not be read reliably from the supplier pages are left out, and you enter
>   them yourself: the sun-wheel diameter of the PM 100 and PULVERISETTE 5/2,
>   the order numbers of Fritsch's 80 ml classic bowls, and the recommended
>   counts of balls larger than 10 mm for Fritsch's classic and 7 premium
>   bowls.
> - **Optimiser.** It varies only speed and time. It fits all experiments in a
>   project together, even ones recorded with a different mill, jar or balls.
>   It has been tested only on a made-up response, where it beat random search
>   by a modest margin. Far from any experiment its uncertainty is too small,
>   so the uncertainty map shows where it has data, not a reliable error bar.
> - **Platforms.** Tested on Apple-silicon Macs and on Linux (in CI). Intel
>   Macs are supported by the environment but untested; Windows is not
>   supported.

## What it does

- **Projects**, saved as JSON files.
- **Chemicals** looked up in [PubChem](https://pubchem.ncbi.nlm.nih.gov) by
  CAS number: name, formula, molar mass and, where available, density.
  PubChem often has several compounds for one CAS number, so you pick the
  right one by its formula.
- **Weighing**: the mass of each precursor from the target composition in mole
  fractions and the final batch mass, and the formula and atom fractions of
  the final product.
- **Milling setup**: planetary mills and jars from Retsch and Fritsch, with ball
  material, diameter and count. Gives the gravimetric and volumetric
  ball-to-powder ratio, and refuses a setup where balls plus powder fill more
  than 1/3 of the jar.
- **Next experiment**: Bayesian optimisation with
  [BoTorch](https://botorch.org) over sun-wheel speed and milling time. The
  first 2 experiments come from a space-filling design; after that, a
  Gaussian-process model suggests the point with the highest expected
  improvement, with its predicted conversion and uncertainty. Maps of the
  predicted conversion and uncertainty over speed and time show what the
  model has learnt and where the suggestion lies.
- **GUI**: a [PySide6](https://doc.qt.io/qtforpython-6/) desktop app with a
  native macOS look.

The full specification is in [`docs/spec.qmd`](docs/spec.qmd).

## Mill and jar catalogue

[`src/milling_doe/data/planetary_mills.json`](src/milling_doe/data/planetary_mills.json)
lists these planetary ball mills:

- **Retsch**: PM 100, PM 200, PM 300 and PM 400 (including the PM 400 MA
  variants).
- **Fritsch**: PULVERISETTE 5 premium, 7 premium, 7 classic, 6 classic, 5/4
  classic and 5/2 classic.

For each mill and jar it records the dimensions, the recommended sample amount
and ball charge, and the ball densities. Every value was read from the
supplier's website and cites the page it came from. A value that could not be
read reliably is left out, and the program asks you for it when it needs it.

## Getting started

1. Clone the repository and install [pixi](https://pixi.sh).
2. Run the checks and build the docs:

   ```bash
   pixi run check
   ```

   ```bash
   pixi run docs
   ```

3. Start the app:

   ```bash
   pixi run app
   ```

   To open a saved project straight away: `pixi run app path/to/project.json`.

4. On a Mac, to start it like any other app, without a terminal:

   ```bash
   pixi run install-app
   ```

   This creates **Milling DOE.app** in `~/Applications`. Open it from Finder,
   Launchpad, Spotlight or the Dock (drag it there to keep it). It runs the
   code in this folder, so it picks up updates by itself; if you move the
   folder, run `pixi run install-app` again. Its output, including any errors,
   goes to `~/Library/Logs/Milling DOE.log`. To remove it, delete
   `~/Applications/Milling DOE.app`.

## Development

| Command | What it does |
|---|---|
| `pixi run app` | Starts the desktop app |
| `pixi run install-app` | Creates Milling DOE.app in ~/Applications (macOS) |
| `pixi run test` | Runs the tests ([pytest](https://docs.pytest.org) + [hypothesis](https://hypothesis.readthedocs.io)) |
| `pixi run lint` | Checks for common mistakes and formatting ([ruff](https://docs.astral.sh/ruff)) |
| `pixi run format` | Fixes what ruff can fix, and formats the code |
| `pixi run typecheck` | Checks type annotations ([mypy](https://mypy.readthedocs.io), strict) |
| `pixi run check` | Runs lint, typecheck and test: must pass before a change is done |
| `pixi run docs` | Renders the [Quarto](https://quarto.org) site in `docs/`, running every validation document |
| `pixi run preview` | Opens a live preview of `docs/` |

CI runs `pixi run check` and `pixi run docs` on every pull request and every
push to `main`.

Inside the code all quantities are in SI units (kg, m, s, rad/s). User units
(g, mm, rpm, min, %) are converted only at the GUI and file boundary.

Add dependencies with pixi so they go in `pyproject.toml`:

```bash
pixi add --pypi botorch                     # a dependency of the package
```

```bash
pixi add --pypi --feature dev pytest-cov    # a development tool
```

## Layout

```
pyproject.toml   package metadata, pixi environment and tasks, tool configuration
CLAUDE.md        instructions Claude Code reads at the start of every session
src/milling_doe/ the package; data/ holds the mill and jar catalogue, gui/ the app
tests/           pytest tests
docs/            Quarto site: spec.qmd, and validation documents in validation/
```

## Working with Claude Code

This project is developed with [Claude Code](https://claude.com/claude-code).
[`CLAUDE.md`](CLAUDE.md) holds the decisions and rules it follows in every
session. `.claude/settings.json` enables the group's
[git plugin](https://github.com/tolborg-group/group-skills): run
`pixi run setup-claude` once to install it, then `pixi run sync` to commit,
pull and push with Claude's help.
