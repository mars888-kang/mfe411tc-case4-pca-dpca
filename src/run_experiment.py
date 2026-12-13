"""Run the fixed Route A comparison with `python -m src.run_experiment`."""

import argparse
import csv
import hashlib
import json
import platform
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import numpy as np
from threadpoolctl import threadpool_limits

from .experiment_plots import comparison_figures, contribution_figure, fault_timeline
from .experiment_summary import experiment_summary
from .monitoring import (
    ALARM_RULES, CALIBRATION_FAR, DPCA_LAG, FIT_ROWS, MAX_FAR_INCREASE, MAX_HELDOUT_FAR,
    RETAINED_VARIANCE, SCORE_REFERENCE_QUANTILE, alarm_mask, alarm_metrics,
    calibrate_threshold, first_alarm_contributions, fit_monitor, read_observations, score_aligned,
)
from .prepare_dataset import AUDIT, FAULTS, FAULT_ONSET_INDEX, FEATURES, ROOT, SAMPLE_MINUTES, prepare


CONTRIBUTION_COLUMNS = (
    "model", "fault_id", "episode_start_index", "episode_end_index", "feature",
    "mean_squared_residual_sum_across_lags", "share_of_mean_q",
)


def load_verified_run(record, rows):
    """Check the prepared file against the dataset manifest before parsing."""
    path = ROOT / record["prepared_path"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != record["prepared_sha256"]:
        raise ValueError(f"Dataset manifest checksum mismatch for {path.name}")
    return read_observations(path, rows, bool(record["fault_id"]))


def fit_and_calibrate(normal_train, log):
    """Fit on the earlier normal block and set thresholds on the later block."""
    fit = normal_train[:FIT_ROWS]
    calibration = normal_train[FIT_ROWS:]
    models = {}
    for name, lag in (("PCA", 0), ("DPCA", DPCA_LAG)):
        start = perf_counter()
        monitor = fit_monitor(fit, lag)
        training_seconds = perf_counter() - start

        start = perf_counter()
        joint = monitor.joint_score(score_aligned(monitor, calibration))
        threshold = calibrate_threshold(joint, CALIBRATION_FAR)
        calibration_seconds = perf_counter() - start

        cumulative = np.cumsum(monitor.pca.explained_variance_ratio_)
        exceeds = int(np.count_nonzero(joint > threshold))
        config = {
            "lag": lag,
            "fitting_samples": len(fit) - lag,
            "features": monitor.scaler.n_features_in_,
            "retained_components": monitor.retained,
            "retained_variance_ratio_achieved": float(cumulative[monitor.retained - 1]),
            "explained_variance_ratio": monitor.pca.explained_variance_ratio_.tolist(),
            "cumulative_explained_variance_ratio": cumulative.tolist(),
            "t2_fit_reference": float(monitor.references[0]),
            "q_fit_reference": float(monitor.references[1]),
            "joint_threshold": threshold,
            "equivalent_t2_limit": float(threshold * monitor.references[0]),
            "equivalent_q_limit": float(threshold * monitor.references[1]),
            "calibration_samples_scored": len(joint),
            "calibration_exceedance_samples": exceeds,
            "calibration_far_observed": exceeds / len(joint),
            "training_seconds": training_seconds,
            "calibration_seconds": calibration_seconds,
        }
        models[name] = {"monitor": monitor, "configuration": config}
        log.write(f"{name}: fit {config['fitting_samples']} x {config['features']}, retained {monitor.retained}, "
                  f"calibration {exceeds}/{len(joint)}, threshold {threshold:.12g}, "
                  f"fit {training_seconds:.9f} s, calibration {calibration_seconds:.9f} s\n")
    return models


def evaluate_run(models, observations, fault_id, log):
    """Score both models at identical timestamps and collect per-rule evidence."""
    indices = np.arange(DPCA_LAG, len(observations))
    onset = FAULT_ONSET_INDEX if fault_id else None
    metrics, timelines, contributions = [], {}, {}
    for name, fitted in models.items():
        monitor = fitted["monitor"]
        config = fitted["configuration"]
        threshold = config["joint_threshold"]
        start = perf_counter()
        scores = score_aligned(monitor, observations)
        joint = monitor.joint_score(scores)
        alarms = {rule: alarm_mask(joint, threshold, length) for rule, length in ALARM_RULES.items()}
        monitoring_seconds = perf_counter() - start

        rule_metrics = {rule: alarm_metrics(indices, mask, onset) for rule, mask in alarms.items()}
        for rule, result in rule_metrics.items():
            metrics.append({
                "model": name, "rule": rule, "fault_id": fault_id,
                "run": f"fault_{fault_id:02d}_test" if fault_id else "normal_test",
                **result,
                "monitoring_seconds_shared_between_rules": monitoring_seconds,
                "monitoring_ms_per_scored_observation": monitoring_seconds * 1000 / len(indices),
            })
            log.write(f"{name} {rule} fault_id={fault_id}: FAR={result['far']:.6f}, "
                      f"FDR={result['fdr']}, first={result['first_detection_sample_index']}, "
                      f"delay_min={result['delay_minutes']}, missed={result['missed_detection']}, "
                      f"monitoring={monitoring_seconds:.9f} s (shared)\n")

        if onset is not None:
            primary = alarms["single"]
            episode = first_alarm_contributions(indices, primary, scores.residual, onset)
            contributions[name] = []
            if episode is not None:
                first, last, means = episode
                mean_q = float(means.sum())
                contributions[name] = [
                    {"model": name, "fault_id": fault_id, "episode_start_index": first,
                     "episode_end_index": last, "feature": feature,
                     "mean_squared_residual_sum_across_lags": float(value),
                     "share_of_mean_q": float(value / mean_q) if mean_q else 0.0}
                    for feature, value in zip(FEATURES, means, strict=True)
                ]
            limits = (config["equivalent_t2_limit"], config["equivalent_q_limit"])
            first_detection = rule_metrics["single"]["first_detection_sample_index"]
            timelines[name] = (scores, limits, first_detection)
    return indices, metrics, timelines, contributions


def write_csv(path, rows, columns=None):
    """Write the supplied records, allowing header-only output with an explicit schema."""
    columns = list(rows[0]) if columns is None else columns
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(output, log):
    """Execute the fixed protocol on verified inputs and write assessment evidence."""
    manifest = json.loads(AUDIT.read_text(encoding="utf-8"))
    records = {Path(record["prepared_path"]).stem: record for record in manifest["runs"]}
    training = load_verified_run(records["normal_train"], rows=500)
    log.write(f"Python {platform.python_version()}, source revision {manifest['source_revision']}\n")
    log.write("Settings: 350/150 chronological split, variance 90%, DPCA lag 2, nominal FAR 1%, single CPU thread.\n")

    # Finish fitting and calibration before any test observations are loaded.
    models = fit_and_calibrate(training, log)
    figures = output / "figures"
    figures.mkdir(exist_ok=True)
    with (ROOT / "config" / "variables.csv").open(encoding="utf-8", newline="") as stream:
        descriptions = {row["feature"]: row["description"] for row in csv.DictReader(stream)}

    metrics, contribution_rows = [], []
    for fault in (0, *FAULTS):
        name = f"fault_{fault:02d}_test" if fault else "normal_test"
        observations = load_verified_run(records[name], rows=960)
        indices, rows, timelines, contributions = evaluate_run(models, observations, fault, log)
        metrics.extend(rows)
        if fault:
            fault_timeline(figures, fault, indices, timelines)
            contribution_figure(figures, fault, contributions, descriptions)
            contribution_rows.extend(row for by_model in contributions.values() for row in by_model)

    configuration = {
        "source_revision": manifest["source_revision"],
        "prepared_files_sha256": {name: record["prepared_sha256"] for name, record in records.items()},
        "feature_order": FEATURES,
        "fault_ids": FAULTS,
        "sampling_interval_minutes": SAMPLE_MINUTES,
        "fault_onset_index_zero_based": FAULT_ONSET_INDEX,
        "fit_indices_inclusive": (0, FIT_ROWS - 1),
        "calibration_indices_inclusive": (FIT_ROWS, len(training) - 1),
        "calibration_scored_indices_inclusive": (FIT_ROWS + DPCA_LAG, len(training) - 1),
        "test_scored_indices_inclusive": (DPCA_LAG, 959),
        "lag_feature_order": "current block, one sample back, two samples back",
        "standardization": "StandardScaler per model feature, fitting block only",
        "pca_solver": "full deterministic SVD",
        "random_seed": None,
        "retained_variance_target": RETAINED_VARIANCE,
        "joint_score": "max(T2 / fit_T2_reference, Q / fit_Q_reference)",
        "fitting_reference_quantile_linear": SCORE_REFERENCE_QUANTILE,
        "threshold_rule": "(n - floor(n * nominal_calibration_far))-th smallest joint calibration score; strict >",
        "nominal_calibration_far": CALIBRATION_FAR,
        "consecutive_exceedances": ALARM_RULES,
        "heldout_dpca_far_cap": MAX_HELDOUT_FAR,
        "heldout_dpca_minus_pca_far_cap": MAX_FAR_INCREASE,
        "timing_scope": "perf_counter, in-memory batch computation, excludes file IO, metrics and plotting",
        "environment": {"python": platform.python_version(), "system": platform.system(), "cpu_threads": 1,
                        **{package: version(package) for package in ("numpy", "pandas", "scipy", "scikit-learn", "matplotlib")}},
        "models": {name: fitted["configuration"] for name, fitted in models.items()},
    }
    write_csv(output / "metrics.csv", metrics)
    write_csv(output / "contributions.csv", contribution_rows, CONTRIBUTION_COLUMNS)
    (output / "model_configuration.json").write_text(json.dumps(configuration, indent=2) + "\n", encoding="utf-8")
    comparison_figures(figures, models, metrics, FAULTS)
    (output / "experiment_summary.md").write_text(
        experiment_summary(metrics, configuration, contribution_rows), encoding="utf-8"
    )
    log.write(f"Wrote {len(metrics)} metric rows, {len(contribution_rows)} contribution rows and 14 figures.\n")


def main():
    """Optionally prepare raw inputs, then run the experiment in a new output location."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs")
    parser.add_argument("--prepare", action="store_true", help="Verify and prepare pinned raw inputs before fitting.")
    args = parser.parse_args()
    output = args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    try:
        log = (output / "run_log.txt").open("x", encoding="utf-8")
    except FileExistsError:
        parser.error(f"{output / 'run_log.txt'} already exists. Select a fresh --output-dir.")
    with log, threadpool_limits(limits=1):
        if args.prepare:
            prepare()
        run(output, log)
    print(f"Experiment complete. Evidence written to {output}.")


if __name__ == "__main__":
    main()
