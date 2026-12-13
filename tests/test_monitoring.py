"""Verification for temporal alignment, calibration isolation and alarm metrics."""

import io

import numpy as np
import pytest
from threadpoolctl import threadpool_limits

from src.monitoring import (
    DPCA_LAG, FIT_ROWS, RETAINED_VARIANCE, alarm_mask, alarm_metrics,
    calibrate_threshold, first_alarm_contributions, lag_features, read_observations, score_aligned,
)
from src.prepare_dataset import FAULT_ONSET_INDEX, FEATURES, PREPARED
from src.run_experiment import FAULTS, evaluate_run, fit_and_calibrate


@pytest.fixture(scope="module")
def fitted():
    with threadpool_limits(limits=1):
        training = read_observations(PREPARED / "normal_train.csv", rows=500, fault=False)
        return training, fit_and_calibrate(training, io.StringIO())


def test_lags_use_present_and_past_within_each_block():
    raw = np.arange(14).reshape(7, 2)
    np.testing.assert_array_equal(lag_features(raw, 2)[0], [4, 5, 2, 3, 0, 1])
    np.testing.assert_array_equal(lag_features(raw, 2)[-1], [12, 13, 10, 11, 8, 9])
    second_block = lag_features(raw[3:], 2)
    np.testing.assert_array_equal(second_block[0], [10, 11, 8, 9, 6, 7])
    assert lag_features(raw, 0).shape == raw.shape
    with pytest.raises(ValueError):
        lag_features(raw[:2], 2)


def test_dimensions_onset_and_nonnegative_scores(fitted):
    training, models = fitted
    assert training.shape == (500, 52)
    assert lag_features(training[:FIT_ROWS], 2).shape == (348, 156)
    assert lag_features(training[FIT_ROWS:], 2).shape == (148, 156)
    for fault in (0, *FAULTS):
        name = f"fault_{fault:02d}_test" if fault else "normal_test"
        path = PREPARED / f"{name}.csv"
        observations = read_observations(path, rows=960, fault=bool(fault))
        assert observations.shape == (960, 52)
        labels = np.loadtxt(path, delimiter=",", skiprows=1, usecols=2)
        np.testing.assert_array_equal(np.flatnonzero(labels), np.arange(160, 960) if fault else [])
        for fitted_model in models.values():
            monitor = fitted_model["monitor"]
            scored = score_aligned(monitor, observations)
            assert len(scored.q) == 958
            assert (np.isfinite(scored.t2) & (scored.t2 >= 0)).all()
            assert (np.isfinite(scored.q) & (scored.q >= 0)).all()
            np.testing.assert_allclose(scored.q, np.sum(scored.residual**2, axis=1))
            cumulative = np.cumsum(monitor.pca.explained_variance_ratio_)
            assert cumulative[monitor.retained - 1] >= RETAINED_VARIANCE
            assert monitor.retained == 1 or cumulative[monitor.retained - 2] < RETAINED_VARIANCE


def test_calibration_cannot_change_fit_and_test_cannot_change_calibration(fitted):
    training, original = fitted
    changed = training.copy()
    changed[FIT_ROWS:] += 1000
    with threadpool_limits(limits=1):
        changed_models = fit_and_calibrate(changed, io.StringIO())
    for name, item in original.items():
        baseline = item["monitor"]
        modified = changed_models[name]["monitor"]
        expected = lag_features(training[:FIT_ROWS], baseline.lag).mean(axis=0)
        np.testing.assert_allclose(baseline.scaler.mean_, expected)
        np.testing.assert_allclose(baseline.scaler.mean_, modified.scaler.mean_, rtol=1e-10, atol=1e-12)
        np.testing.assert_allclose(baseline.pca.components_, modified.pca.components_, rtol=1e-10, atol=1e-12)
        np.testing.assert_allclose(baseline.references, modified.references, rtol=1e-10, atol=1e-12)
        assert item["configuration"]["joint_threshold"] != changed_models[name]["configuration"]["joint_threshold"]

    snapshots = {
        name: (item["monitor"].pca.components_.copy(), item["configuration"]["joint_threshold"])
        for name, item in original.items()
    }
    test = read_observations(PREPARED / "normal_test.csv", rows=960, fault=False)
    for test_input in (test, test * 10):
        indices, rows, _, _ = evaluate_run(original, test_input, 0, io.StringIO())
        np.testing.assert_array_equal(indices, np.arange(DPCA_LAG, 960))
        assert all(row["normal_samples"] == 958 for row in rows)
    for name, (components, threshold) in snapshots.items():
        np.testing.assert_array_equal(original[name]["monitor"].pca.components_, components)
        assert original[name]["configuration"]["joint_threshold"] == threshold


def test_calibration_uses_strict_threshold_and_run_rule_cannot_backdate():
    values = np.arange(148, dtype=float)
    threshold = calibrate_threshold(values, 0.01)
    assert threshold == 146
    assert alarm_mask(values, threshold, 1).sum() == 1
    tied = np.ones(148)
    assert alarm_mask(tied, calibrate_threshold(tied, 0.01), 1).sum() == 0
    np.testing.assert_array_equal(alarm_mask(np.array([2, 2, 2, 2, 0, 2, 2]), 1, 3),
                                  [False, False, True, True, False, False, False])


def test_metrics_denominators_delay_and_misses():
    indices = np.arange(DPCA_LAG, 960)
    alarms = np.isin(indices, [5, 159, 160, 163])
    result = alarm_metrics(indices, alarms, FAULT_ONSET_INDEX)
    assert result["normal_samples"] == 158 and result["far"] == 2 / 158
    assert result["post_fault_samples"] == 800 and result["fdr"] == 2 / 800
    assert result["first_detection_sample_index"] == 160
    assert result["delay_samples"] == 0 and result["delay_minutes"] == 0
    assert result["alarm_at_last_prefault_sample"]
    delayed = alarm_metrics(indices, indices == 163, FAULT_ONSET_INDEX)
    assert delayed["delay_samples"] == 3 and delayed["delay_minutes"] == 9
    missed = alarm_metrics(indices, indices == 159, FAULT_ONSET_INDEX)
    assert missed["fdr"] == 0 and missed["missed_detection"]
    assert missed["delay_samples"] is None and missed["delay_minutes"] is None
    independent = alarm_metrics(indices, alarms, None)
    assert independent["normal_samples"] == 958 and independent["far"] == 4 / 958
    assert independent["fdr"] is None and independent["missed_detection"] is None


def test_contributions_cover_first_post_onset_episode_and_sum_lag_squares():
    values = np.zeros((7, 3, len(FEATURES)))
    values[2:4, :, 0] = [1, -2, 3]
    values[2:4, 2, 1] = [2, 4]
    values[5:, :, 0] = 100
    indices = np.arange(158, 165)
    alarms = np.array([True, False, True, True, False, True, True])
    residual = values.reshape(7, -1)
    first, last, contributions = first_alarm_contributions(indices, alarms, residual, 160)
    assert (first, last) == (160, 161)
    np.testing.assert_array_equal(contributions[:2], [14, 10])
    assert contributions.sum() == np.mean(np.sum(residual[2:4] ** 2, axis=1))
    assert first_alarm_contributions(indices, alarms & (indices < 160), residual, 160) is None
