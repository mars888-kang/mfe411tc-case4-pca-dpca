"""Check provenance and evidence safeguards without fitting any models."""

import shutil
import sys

import pytest

from src import prepare_dataset, run_experiment
from src.prepare_dataset import ROOT
from src.verify_results import verify_results


def test_source_mismatch_preserves_prepared_outputs(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    shutil.copytree(prepare_dataset.RAW, raw)
    prepared = tmp_path / "prepared"
    prepared.mkdir()
    saved_input = prepared / "normal_train.csv"
    saved_input.write_bytes(b"existing prepared data")
    manifest = tmp_path / "manifest.json"
    manifest.write_bytes(b"existing manifest")

    # Change a digit in the last file without changing its matrix shape.
    last_file = raw / "d14_te.dat"
    last_file.write_bytes(last_file.read_bytes().replace(b"0", b"1", 1))
    for name, path in (("ROOT", tmp_path), ("RAW", raw), ("PREPARED", prepared), ("AUDIT", manifest)):
        monkeypatch.setattr(prepare_dataset, name, path)

    with pytest.raises(ValueError, match="d14_te.dat SHA-256 mismatch"):
        prepare_dataset.prepare()
    assert saved_input.read_bytes() == b"existing prepared data"
    assert manifest.read_bytes() == b"existing manifest"
    assert list(prepared.iterdir()) == [saved_input]


def test_experiment_refuses_to_overwrite_existing_log(tmp_path, monkeypatch, capsys):
    log = tmp_path / "run_log.txt"
    log.write_bytes(b"original run log and verification")
    monkeypatch.setattr(sys, "argv", ["run_experiment", "--output-dir", str(tmp_path)])

    def fail_if_executed(*args):
        pytest.fail("The runner attempted to start an experiment in an existing output directory")

    monkeypatch.setattr(run_experiment, "run", fail_if_executed)
    with pytest.raises(SystemExit, match="2"):
        run_experiment.main()
    assert "already exists" in capsys.readouterr().err
    assert log.read_bytes() == b"original run log and verification"


def test_saved_results_comparison_checks_rates_and_excludes_timers(tmp_path):
    reference = ROOT / "outputs"
    for filename in ("metrics.csv", "model_configuration.json", "contributions.csv"):
        shutil.copy2(reference / filename, tmp_path / filename)
    path = tmp_path / "metrics.csv"
    rows = path.read_text(encoding="utf-8").splitlines()
    columns = rows[1].split(",")
    columns[-1] = "0.123"
    rows[1] = ",".join(columns)
    path.write_text("\n".join(rows), encoding="utf-8")
    verify_results(reference, tmp_path)

    far_column = rows[0].split(",").index("far")
    columns[far_column] = "0.123"
    rows[1] = ",".join(columns)
    path.write_text("\n".join(rows), encoding="utf-8")
    with pytest.raises(ValueError, match="metrics.csv"):
        verify_results(reference, tmp_path)
