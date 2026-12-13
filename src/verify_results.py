"""Compare two saved experiment runs without opening the raw data or fitting a model."""

import argparse
import csv
import json
from pathlib import Path


MONITORING_TIMES = {"monitoring_seconds_shared_between_rules", "monitoring_ms_per_scored_observation"}
FIT_TIMES = {"training_seconds", "calibration_seconds"}


def read_csv(path, ignored_columns=frozenset()):
    """Read the saved CSV fields and rows, excluding specified timing columns."""
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None:
            raise ValueError(f"Missing CSV header in {path}")
        fields = set(reader.fieldnames) - ignored_columns
        rows = [{name: value for name, value in row.items() if name not in ignored_columns} for row in reader]
    return fields, rows


def read_configuration(path):
    """Load exact experiment settings and remove measured fit and calibration times."""
    config = json.loads(path.read_text(encoding="utf-8"))
    for model in config["models"].values():
        for timer in FIT_TIMES:
            model.pop(timer)
    return config


def verify_results(reference, candidate):
    """Require exact agreement of the saved scientific records in two directories."""
    for filename, ignored_columns in (("metrics.csv", MONITORING_TIMES), ("contributions.csv", frozenset())):
        if read_csv(reference / filename, ignored_columns) != read_csv(candidate / filename, ignored_columns):
            raise ValueError(f"Saved results differ in {filename}")
    filename = "model_configuration.json"
    if read_configuration(reference / filename) != read_configuration(candidate / filename):
        raise ValueError(f"Saved results differ in {filename}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    try:
        verify_results(args.reference, args.candidate)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")
    print("Saved metrics, model configuration and contributions match with recorded runtimes excluded.")


if __name__ == "__main__":
    main()
