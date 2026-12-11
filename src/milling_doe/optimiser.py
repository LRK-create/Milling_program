"""Suggest the next milling speed and time by Bayesian optimisation.

The search space is sun-wheel speed between the mill's limits and milling
time between 0 and the project's maximum, both scaled to 0-1.

- The first ``N_START`` experiments come from a centred Latin hypercube with a
  fixed seed. Recorded experiments count towards them.
- After that, a Gaussian process (BoTorch ``SingleTaskGP``) is fitted to all
  experiments plus known points at zero time, where conversion is zero at any
  speed. The next point maximises expected improvement over the best
  conversion so far (computed as log expected improvement, which has the same
  maximum and is numerically stable).
- Suggested times are at least ``MIN_TIME_FRACTION`` of the maximum, so zero
  time is never suggested.

``model_map`` evaluates the same model on a grid, to show what it predicts.

The same experiments and seed always give the same suggestion.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import torch
from botorch.acquisition.analytic import LogExpectedImprovement
from botorch.fit import fit_gpytorch_mll
from botorch.models import SingleTaskGP
from botorch.models.transforms.outcome import Standardize
from botorch.optim.optimize import optimize_acqf
from gpytorch.mlls import ExactMarginalLogLikelihood

N_START = 2
"""Experiments proposed by the starting design."""

N_ZERO_TIME_POINTS = 5
"""Known points (speed, t = 0, conversion = 0), spread over the speed range."""

MIN_TIME_FRACTION = 0.01
"""Shortest time suggested by the model, as a fraction of the maximum."""


@dataclass(frozen=True)
class Observation:
    """A recorded experiment, as the optimiser sees it."""

    speed: float
    """rad/s"""
    time: float
    """s"""
    conversion: float
    """Fraction 0-1."""


@dataclass(frozen=True)
class Suggestion:
    """The next experiment to run."""

    speed: float
    """rad/s"""
    time: float
    """s"""
    predicted_conversion: float | None
    """Model's mean prediction, clipped to 0-1. None for the starting design."""
    uncertainty: float | None
    """Model's standard deviation at that point. None for the starting design."""

    @property
    def from_model(self) -> bool:
        """True if the Gaussian-process model chose this point."""
        return self.predicted_conversion is not None


def starting_design(seed: int = 0) -> np.ndarray:
    """The ``N_START`` starting points, scaled to 0-1, shape (N_START, 2).

    A centred Latin hypercube: each parameter range is cut into ``N_START``
    equal strata and each point sits at the centre of one stratum per
    parameter, so no point lies on a boundary (in particular not at t = 0).
    """
    rng = np.random.default_rng(seed)
    columns = [(rng.permutation(N_START) + 0.5) / N_START for _ in range(2)]
    return np.column_stack(columns)


@dataclass(frozen=True)
class ModelMap:
    """The model's prediction on a grid over the search space."""

    speeds: np.ndarray
    """Grid speeds, rad/s, shape (n_speeds,)."""
    times: np.ndarray
    """Grid times, s, shape (n_times,)."""
    mean: np.ndarray
    """Predicted conversion, clipped to 0-1, shape (n_times, n_speeds)."""
    std: np.ndarray
    """Standard deviation of the prediction, shape (n_times, n_speeds)."""


def _check(
    observations: Sequence[Observation],
    speed_range: tuple[float, float],
    max_time: float,
) -> None:
    low, high = speed_range
    if not (0 < low < high):
        raise ValueError("speed range must satisfy 0 < low < high")
    if not max_time > 0:
        raise ValueError("max_time must be positive")
    for obs in observations:
        if not (0.0 <= obs.conversion <= 1.0):
            raise ValueError("conversion must be between 0 and 1")


def _fit(
    observations: Sequence[Observation],
    speed_range: tuple[float, float],
    max_time: float,
) -> SingleTaskGP:
    """Fit the Gaussian process. Call inside a seeded ``fork_rng``."""
    low, high = speed_range
    x_obs = [((o.speed - low) / (high - low), o.time / max_time) for o in observations]
    y_obs = [o.conversion for o in observations]
    x_zero = [(s, 0.0) for s in np.linspace(0.0, 1.0, N_ZERO_TIME_POINTS)]
    train_x = torch.tensor(x_obs + x_zero, dtype=torch.float64)
    train_y = torch.tensor(y_obs + [0.0] * len(x_zero), dtype=torch.float64)
    model = SingleTaskGP(
        train_x, train_y.unsqueeze(-1), outcome_transform=Standardize(m=1)
    )
    fit_gpytorch_mll(ExactMarginalLogLikelihood(model.likelihood, model))
    return model


def model_map(
    observations: Sequence[Observation],
    speed_range: tuple[float, float],
    max_time: float,
    n: int = 41,
    seed: int = 0,
) -> ModelMap:
    """Predicted conversion and its uncertainty on an n × n grid.

    The model is the one ``suggest_next`` fits for the same arguments. It needs
    at least ``N_START`` observations.
    """
    _check(observations, speed_range, max_time)
    if len(observations) < N_START:
        raise ValueError(f"the model needs at least {N_START} experiments")
    if n < 2:
        raise ValueError("the grid needs at least 2 points per side")
    low, high = speed_range
    u = np.linspace(0.0, 1.0, n)
    grid = torch.tensor(
        [(s, t) for t in u for s in u], dtype=torch.float64
    )  # time varies along rows, speed along columns
    with torch.random.fork_rng():
        torch.manual_seed(seed)
        model = _fit(observations, speed_range, max_time)
        with torch.no_grad():
            # One point per batch: only each point's own variance is needed, not
            # the covariance between all n² points.
            posterior = model.posterior(grid.unsqueeze(1))
            mean = posterior.mean.reshape(n, n).numpy()
            std = posterior.variance.sqrt().reshape(n, n).numpy()
    return ModelMap(
        speeds=low + u * (high - low),
        times=u * max_time,
        mean=np.clip(mean, 0.0, 1.0),
        std=std,
    )


def suggest_next(
    observations: Sequence[Observation],
    speed_range: tuple[float, float],
    max_time: float,
    seed: int = 0,
) -> Suggestion:
    """Suggest the speed (rad/s) and time (s) of the next experiment."""
    _check(observations, speed_range, max_time)
    low, high = speed_range

    def to_si(point: Sequence[float]) -> tuple[float, float]:
        return low + float(point[0]) * (high - low), float(point[1]) * max_time

    if len(observations) < N_START:
        speed, time = to_si(starting_design(seed)[len(observations)])
        return Suggestion(speed, time, None, None)

    y_obs = [o.conversion for o in observations]
    with torch.random.fork_rng():
        torch.manual_seed(seed)
        model = _fit(observations, speed_range, max_time)
        acquisition = LogExpectedImprovement(model, best_f=max(y_obs))
        bounds = torch.tensor(
            [[0.0, MIN_TIME_FRACTION], [1.0, 1.0]], dtype=torch.float64
        )
        candidate, _ = optimize_acqf(
            acquisition, bounds=bounds, q=1, num_restarts=10, raw_samples=512
        )
        with torch.no_grad():
            posterior = model.posterior(candidate)
            mean = float(posterior.mean.squeeze())
            std = float(posterior.variance.squeeze().sqrt())

    speed, time = to_si(candidate.squeeze(0).tolist())
    return Suggestion(speed, time, min(1.0, max(0.0, mean)), std)
