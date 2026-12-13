"""Fit, calibrate, and evaluate PCA monitors for the audited TEP observations."""

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler

from .prepare_dataset import FAULT_ONSET_INDEX, FEATURES, SAMPLE_MINUTES


FIT_ROWS = 350
RETAINED_VARIANCE = 0.90
DPCA_LAG = 2
CALIBRATION_FAR = 0.01
SCORE_REFERENCE_QUANTILE = 0.95
ALARM_RULES = {"single": 1, "three_consecutive": 3}
MAX_HELDOUT_FAR = 0.05
MAX_FAR_INCREASE = 0.01


def read_observations(path, rows, fault):
    """Validate the prepared schema and return only physical input variables."""
    frame = pd.read_csv(path)
    expected_columns = ["sample_index", "elapsed_minutes", "fault_active", *FEATURES]
    if list(frame.columns) != expected_columns or len(frame) != rows:
        raise ValueError(f"Unexpected prepared schema or run length in {path.name}")

    indices = np.arange(rows)
    expected_fault = (indices >= FAULT_ONSET_INDEX) if fault else np.zeros(rows, dtype=bool)
    if (not np.array_equal(frame["sample_index"], indices)
            or not np.array_equal(frame["elapsed_minutes"], indices * SAMPLE_MINUTES)
            or not np.array_equal(frame["fault_active"], expected_fault)):
        raise ValueError(f"Invalid timestamps or onset labels in {path.name}")

    features = frame[FEATURES].to_numpy(dtype=float)
    if not np.isfinite(features).all():
        raise ValueError(f"Non-finite process feature in {path.name}")
    return features


def lag_features(observations, lag):
    """Build [x(t), x(t-1), ...] within a single run or split block."""
    rows = len(observations)
    if not 0 <= lag < rows:
        raise ValueError("Lag must be non-negative and smaller than the block length")
    features = np.concatenate(
        [observations[lag - offset:rows - offset] for offset in range(lag + 1)], axis=1
    )
    return np.ascontiguousarray(features)


@dataclass
class Scores:
    """One T², Q and residual vector per scored observation."""

    t2: np.ndarray
    q: np.ndarray
    residual: np.ndarray


@dataclass
class Monitor:
    """Fitted feature scaling, PCA subspace and joint-score references."""

    lag: int
    scaler: StandardScaler
    pca: PCA
    retained: int
    references: np.ndarray

    def score(self, features):
        """Compute T² in the retained subspace and Q from the residual norm."""
        centered = self.scaler.transform(features) - self.pca.mean_
        loadings = self.pca.components_[:self.retained]
        projected = centered @ loadings.T
        residual = centered - projected @ loadings
        return Scores(
            t2=np.sum(projected**2 / self.pca.explained_variance_[:self.retained], axis=1),
            q=np.sum(residual**2, axis=1),
            residual=residual,
        )

    def joint_score(self, scores):
        """Take the larger of T² and Q after dividing by their fitted references."""
        return np.maximum(scores.t2 / self.references[0], scores.q / self.references[1])


def fit_monitor(fit_observations, lag):
    """Fit a monitor from one block of normal observations with a fixed lag order."""
    features = lag_features(fit_observations, lag)
    # Fit each augmented feature on the fitting block, including each lag position.
    scaler = StandardScaler().fit(features)
    pca = PCA(svd_solver="full").fit(scaler.transform(features))
    cumulative = np.cumsum(pca.explained_variance_ratio_)
    retained = int(np.searchsorted(cumulative, RETAINED_VARIANCE) + 1)
    monitor = Monitor(lag, scaler, pca, retained, np.ones(2))

    # Fit-only reference scales put T² and Q on comparable units before calibration.
    scores = monitor.score(features)
    monitor.references = np.quantile(
        np.vstack((scores.t2, scores.q)), SCORE_REFERENCE_QUANTILE, axis=1
    )
    if not np.isfinite(monitor.references).all() or np.any(monitor.references <= 0):
        raise ValueError("Joint score requires positive, finite fitting references")
    return monitor


def score_aligned(monitor, observations):
    """Score time indices 2 through the end for either model."""
    features = lag_features(observations, monitor.lag)
    return monitor.score(features[DPCA_LAG - monitor.lag:])


def calibrate_threshold(joint_scores, nominal_far):
    """Use the (n - floor(n * FAR))-th smallest score, with strict exceedance."""
    n = len(joint_scores)
    budget = math.floor(n * nominal_far)
    return float(np.sort(joint_scores)[n - budget - 1])


def alarm_mask(joint_scores, threshold, consecutive):
    """At time t, require an exceedance at t and each required preceding time."""
    exceeds = joint_scores > threshold
    if consecutive == 1:
        return exceeds
    alarms = np.zeros(len(exceeds), dtype=bool)
    if len(exceeds) >= consecutive:
        windows = np.lib.stride_tricks.sliding_window_view(exceeds, consecutive)
        alarms[consecutive - 1:] = windows.all(axis=1)
    return alarms


def alarm_metrics(indices, alarms, onset):
    """Measure pointwise rates and the first alarm at or after known injection."""
    prefault = np.ones(len(indices), dtype=bool) if onset is None else indices < onset
    normal_count = int(prefault.sum())
    false_alarms = int(alarms[prefault].sum())
    result = {
        "evaluated_samples": len(indices),
        "normal_samples": normal_count,
        "false_alarm_samples": false_alarms,
        "far": false_alarms / normal_count,
        "onset_sample_index": onset,
        "post_fault_samples": None,
        "post_fault_alarm_samples": None,
        "fdr": None,
        "first_detection_sample_index": None,
        "delay_samples": None,
        "delay_minutes": None,
        "missed_detection": None,
        "alarm_at_last_prefault_sample": None,
    }
    if onset is not None:
        postfault = ~prefault
        detections = alarms & postfault
        detected_indices = indices[detections]
        first = int(detected_indices[0]) if len(detected_indices) else None
        delay = first - onset if first is not None else None
        result.update(
            post_fault_samples=int(postfault.sum()),
            post_fault_alarm_samples=len(detected_indices),
            fdr=len(detected_indices) / postfault.sum(),
            first_detection_sample_index=first,
            delay_samples=delay,
            delay_minutes=delay * SAMPLE_MINUTES if delay is not None else None,
            missed_detection=first is None,
            alarm_at_last_prefault_sample=bool(alarms[prefault][-1]),
        )
    return result


def first_alarm_contributions(indices, alarms, residual, onset):
    """Average squared residual contributions over the first post-onset alarm episode."""
    detected = np.flatnonzero(alarms & (indices >= onset))
    if not len(detected):
        return None
    start = int(detected[0])
    following_clear = np.flatnonzero(~alarms[start:])
    stop = start + int(following_clear[0]) if len(following_clear) else len(alarms)

    # Sum lag positions for each physical variable after squaring the residuals.
    by_lag = residual[start:stop].reshape(stop - start, -1, len(FEATURES)) ** 2
    means = by_lag.sum(axis=1).mean(axis=0)
    return int(indices[start]), int(indices[stop - 1]), means
