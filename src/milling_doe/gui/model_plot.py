"""Maps of what the optimiser's model predicts, over speed and time.

Two panels share the axes: predicted conversion and its uncertainty (one
standard deviation). Both show the recorded experiments and the next
suggestion, so the user can see why a point was suggested: high predicted
conversion, high uncertainty, or both. Hovering shows the values under the
cursor.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from matplotlib.axes import Axes
from matplotlib.backend_bases import Event, MouseEvent
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor, QGuiApplication, QPalette
from PySide6.QtWidgets import QToolTip, QVBoxLayout, QWidget

from milling_doe.gui.units import MINUTE, PERCENT, RPM
from milling_doe.optimiser import N_START, ModelMap, Observation, Suggestion, model_map

# Sequential blue ramp, light to dark (dataviz reference palette, steps
# 100-700), and a neutral gray ramp for the uncertainty, so the two measures
# are not read as one scale.
_BLUES = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
_GRAYS = ["#f2f2f2", "#d4d4d4", "#b0b0b0", "#8c8c8c", "#6b6b6b", "#4d4d4d", "#333333"]
_SUGGESTION = {"light": "#f47230", "dark": "#e76624"}  # categorical orange
_INK = {"light": ("#191919", "#666666"), "dark": ("#efefef", "#9c9c9c")}
_HOVER_PIXELS = 10


@dataclass(frozen=True)
class _Shown:
    map: ModelMap
    observations: tuple[Observation, ...]
    suggestion: Suggestion | None


class ModelPlot(QWidget):
    """Predicted conversion and uncertainty maps, redrawn only on change."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.figure = Figure(figsize=(6, 4), layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setMinimumSize(420, 300)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.canvas)
        self.message = ""
        self.shown: _Shown | None = None
        self._key: object = None
        self._panels: list[Axes] = []
        self.canvas.mpl_connect("motion_notify_event", self._hover)

    def show_model(
        self,
        observations: Sequence[Observation],
        speed_range: tuple[float, float] | None,
        max_time: float,
        suggestion: Suggestion | None,
    ) -> None:
        """Fit the model and draw it, unless nothing changed since last time."""
        key = (tuple(observations), speed_range, max_time, suggestion, _mode())
        if key == self._key:
            return
        self._key = key
        if speed_range is None:
            self._show_message("Choose a milling setup to see the model.")
            return
        if len(observations) < N_START:
            self._show_message(
                f"The model maps appear once {N_START} experiments are recorded "
                f"({len(observations)} so far)."
            )
            return
        try:
            m = model_map(observations, speed_range, max_time)
        except ValueError as error:
            self._show_message(str(error).capitalize() + ".")
            return
        self.shown = _Shown(m, tuple(observations), suggestion)
        self.message = ""
        self._draw()

    def _show_message(self, text: str) -> None:
        self.shown = None
        self.message = text
        self.figure.clear()
        self._panels = []
        ink, secondary = _INK[_mode()]
        self.figure.set_facecolor(_surface())
        self.figure.text(
            0.5, 0.5, text, ha="center", va="center", wrap=True, color=secondary
        )
        self.canvas.draw_idle()

    def _draw(self) -> None:
        assert self.shown is not None
        m, observations, suggestion = (
            self.shown.map,
            self.shown.observations,
            (self.shown.suggestion),
        )
        mode = _mode()
        ink, secondary = _INK[mode]
        dark = mode == "dark"
        self.figure.clear()
        self.figure.set_facecolor(_surface())
        speeds, times = m.speeds / RPM, m.times / MINUTE
        panels = self.figure.subplots(1, 2, sharey=True)
        self._panels = list(panels)
        for ax, values, ramp, title, top in [
            (panels[0], m.mean, _BLUES, "Predicted conversion", 100.0),
            (panels[1], m.std, _GRAYS, "Uncertainty (± 1 SD)", None),
        ]:
            cmap = LinearSegmentedColormap.from_list(
                title, ramp[::-1] if dark else ramp
            )
            mesh = ax.pcolormesh(
                speeds,
                times,
                values / PERCENT,
                cmap=cmap,
                shading="gouraud",
                vmin=0.0,
                vmax=top,
                rasterized=True,
            )
            bar = self.figure.colorbar(
                mesh, ax=ax, location="bottom", shrink=0.9, aspect=30
            )
            bar.set_label("%", color=secondary, fontsize=9)
            bar.outline.set_visible(False)
            bar.ax.tick_params(colors=secondary, labelsize=8, length=0)
            ax.set_title(title, color=ink, fontsize=10, loc="left")
            ax.set_xlabel("Speed (rpm)", color=secondary, fontsize=9)
            ax.tick_params(colors=secondary, labelsize=8, length=3)
            for spine in ax.spines.values():
                spine.set_visible(False)
            ax.set_facecolor(_surface())
            ax.plot(
                [o.speed / RPM for o in observations],
                [o.time / MINUTE for o in observations],
                linestyle="none",
                marker="o",
                markersize=8,
                markerfacecolor=_surface(),
                markeredgecolor=ink,
                markeredgewidth=2,
                clip_on=False,  # points on the edge of the range
                zorder=3,
            )
            if suggestion is not None:
                ax.plot(
                    [suggestion.speed / RPM],
                    [suggestion.time / MINUTE],
                    linestyle="none",
                    marker="D",
                    markersize=10,
                    markerfacecolor=_SUGGESTION[mode],
                    markeredgecolor=_surface(),
                    markeredgewidth=2,
                    clip_on=False,
                    zorder=4,
                )
        panels[0].set_ylabel("Milling time (min)", color=secondary, fontsize=9)
        handles = [
            Line2D([], [], linestyle="none", marker="o", markersize=8,
                   markerfacecolor=_surface(), markeredgecolor=ink,
                   markeredgewidth=2, label="Experiments"),
        ]  # fmt: skip
        if suggestion is not None:
            handles.append(
                Line2D([], [], linestyle="none", marker="D", markersize=9,
                       markerfacecolor=_SUGGESTION[mode], markeredgecolor=_surface(),
                       markeredgewidth=2, label="Next suggestion")
            )  # fmt: skip
        legend = self.figure.legend(
            handles=handles,
            loc="outside upper right",
            ncols=len(handles),
            frameon=False,
            fontsize=9,
        )
        for text in legend.get_texts():
            text.set_color(secondary)
        self.canvas.draw_idle()

    def hover_text(self, ax: Axes, speed_rpm: float, time_min: float) -> str:
        """What the tooltip says at a point of a panel, in user units."""
        assert self.shown is not None
        m = self.shown.map
        to_pixels = ax.transData.transform
        here = to_pixels((speed_rpm, time_min))
        for n, o in enumerate(self.shown.observations, start=1):
            there = to_pixels((o.speed / RPM, o.time / MINUTE))
            if np.hypot(*(here - there)) <= _HOVER_PIXELS:
                return (
                    f"Experiment {n}: {o.speed / RPM:.0f} rpm, "
                    f"{o.time / MINUTE:.0f} min, {o.conversion / PERCENT:.0f} % "
                    "conversion"
                )
        s = self.shown.suggestion
        if s is not None:
            there = to_pixels((s.speed / RPM, s.time / MINUTE))
            if np.hypot(*(here - there)) <= _HOVER_PIXELS:
                return (
                    f"Next suggestion: {s.speed / RPM:.0f} rpm, "
                    f"{s.time / MINUTE:.0f} min"
                )
        i = int(np.argmin(abs(m.times / MINUTE - time_min)))
        j = int(np.argmin(abs(m.speeds / RPM - speed_rpm)))
        return (
            f"{speed_rpm:.0f} rpm, {time_min:.0f} min\n"
            f"Predicted conversion {m.mean[i, j] / PERCENT:.0f} % "
            f"± {m.std[i, j] / PERCENT:.0f} %"
        )

    def _hover(self, event: Event) -> None:
        if (
            not isinstance(event, MouseEvent)
            or self.shown is None
            or event.inaxes not in self._panels
            or event.xdata is None
            or event.ydata is None
        ):
            QToolTip.hideText()
            return
        text = self.hover_text(event.inaxes, event.xdata, event.ydata)
        QToolTip.showText(QCursor.pos(), text, self.canvas)


def _mode() -> str:
    hints = QGuiApplication.styleHints()
    return "dark" if hints.colorScheme() == Qt.ColorScheme.Dark else "light"


def _surface() -> str:
    """The window background, so the plot sits on the native surface."""
    return str(QGuiApplication.palette().color(QPalette.ColorRole.Window).name())
