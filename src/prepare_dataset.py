"""Audit and prepare the selected classic Tennessee Eastman Process runs."""

import csv
import hashlib
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "braatz"
PREPARED = ROOT / "data" / "prepared"
AUDIT = ROOT / "outputs" / "dataset_manifest.json"
SOURCE = "https://github.com/camaramm/tennessee-eastman-profBraatz"
REVISION = "0643318858ce7c87292bd59820b459e12a13d009"
SAMPLE_MINUTES = 3
FAULT_ONSET_INDEX = 160
FAULTS = (1, 3, 4, 13, 14)
FEATURES = [f"xmeas_{n:02d}" for n in range(1, 42)] + [
    f"xmv_{n:02d}" for n in range(1, 12)
]
RUNS = {
    "d00.dat": "normal_train",
    "d00_te.dat": "normal_test",
    "d01_te.dat": "fault_01_test",
    "d03_te.dat": "fault_03_test",
    "d04_te.dat": "fault_04_test",
    "d13_te.dat": "fault_13_test",
    "d14_te.dat": "fault_14_test",
}

# SHA-256 of the audited Git blobs at REVISION, before any checkout conversion.
SOURCE_SHA256 = {
    "d00.dat": "4c3c0b11eefacf93e5d2529e2866d7a625e37aa9153d0f95fae17a6c9e560deb",
    "d00_te.dat": "57d56da4199e3d73582855d810be1d13d931386fd728bf1694798c7b0a03678c",
    "d01_te.dat": "e7e6992fb39664e739fccbc001a1c5d5f7cb21829544f734ca3f282c26f680e5",
    "d03_te.dat": "b7bf6f2ed7cff0a5577898b009edd252b9bdf6ee9ff7dbeacf9af9aa4c6abace",
    "d04_te.dat": "1ccb488dd5feac11aad54623451168abef066229e685872597897800363916f9",
    "d13_te.dat": "2e34e0c427d6e41d77d6cae76550b7e95004f9f13bc093278ecf5c282a1c9f03",
    "d14_te.dat": "e8976d056c0769cebbcec3bcba89d2468040ccae7acbea55ebc3b2e56b217396",
    "LICENSE": "70a00a943dd2ef2a1749e694fca4340b588a9c71764e9860d4854e1362a8030d",
}


def read_verified_source(path):
    """Return source bytes only when they match the pinned SHA-256 digest."""
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != SOURCE_SHA256[path.name]:
        raise ValueError(f"{path.name} SHA-256 mismatch for {REVISION}. "
                         "Fetch the original bytes from the pinned release.")
    return data


def read_run(path):
    """Parse one source matrix and orient its samples for time-series scoring."""
    raw_bytes = read_verified_source(path)
    tokens = [line.split() for line in raw_bytes.decode("ascii").splitlines()]
    if not tokens or not tokens[0] or any(len(row) != len(tokens[0]) for row in tokens):
        raise ValueError(f"Empty or nonrectangular table in {path.name}")

    values = [tuple(float(token) for token in row) for row in tokens]
    raw_shape = (len(values), len(values[0]))
    is_training = path.name == "d00.dat"
    expected = (len(FEATURES), 500) if is_training else (960, len(FEATURES))
    if raw_shape != expected:
        raise ValueError(f"{path.name} has shape {raw_shape}, expected {expected}")
    if is_training:
        values = list(zip(*values, strict=True))

    nan_count = sum(math.isnan(value) for row in values for value in row)
    infinity_count = sum(math.isinf(value) for row in values for value in row)
    if nan_count or infinity_count:
        raise ValueError(f"{path.name} contains {nan_count} NaN and {infinity_count} infinite values")

    record = {
        "raw_path": path.relative_to(ROOT).as_posix(),
        "source_url": f"{SOURCE}/blob/{REVISION}/{path.name}",
        "raw_bytes": len(raw_bytes),
        "git_blob_sha1": hashlib.sha1(f"blob {len(raw_bytes)}\0".encode("ascii") + raw_bytes).hexdigest(),
        "raw_sha256": SOURCE_SHA256[path.name],
        "raw_shape": raw_shape,
        "raw_orientation": "variables_by_samples" if is_training else "samples_by_variables",
        "prepared_shape_excluding_metadata": (len(values), len(FEATURES)),
        "nan_count": nan_count,
        "infinity_count": infinity_count,
        "constant_features": [
            name for name, column in zip(FEATURES, zip(*values), strict=True)
            if min(column) == max(column)
        ],
    }
    return values, record


def prepare():
    """Produce the seven prepared runs and their provenance manifest."""
    # Verify all source files before creating or replacing prepared artifacts.
    read_verified_source(RAW / "LICENSE")
    runs = {name: read_run(RAW / name) for name in RUNS}
    normal_test = runs["d00_te.dat"][0]
    PREPARED.mkdir(parents=True, exist_ok=True)
    records = []
    for name, (values, record) in runs.items():
        fault_id = int(name[1:3])
        onset = FAULT_ONSET_INDEX if fault_id else None
        path = PREPARED / f"{RUNS[name]}.csv"
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["sample_index", "elapsed_minutes", "fault_active", *FEATURES])
            for index, row in enumerate(values):
                active_fault = int(onset is not None and index >= onset)
                writer.writerow([index, index * SAMPLE_MINUTES, active_fault, *row])

        record.update(
            prepared_path=path.relative_to(ROOT).as_posix(),
            prepared_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            fault_id=fault_id,
            fault_onset_index_zero_based=onset,
            normal_samples=len(values) if onset is None else onset,
            fault_active_samples=0 if onset is None else len(values) - onset,
        )
        if onset is not None:
            record["prefault_rows_exactly_equal_to_normal_test"] = sum(
                fault_row == normal_row for fault_row, normal_row in
                zip(values[:onset], normal_test[:onset], strict=True)
            )
        records.append(record)

    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "source_repository": SOURCE,
        "source_revision": REVISION,
        "license_url": f"{SOURCE}/blob/{REVISION}/LICENSE",
        "license_sha256": SOURCE_SHA256["LICENSE"],
        "sampling_interval_minutes": SAMPLE_MINUTES,
        "feature_columns_in_order": FEATURES,
        "runs": records,
    }
    AUDIT.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Prepared {len(records)} runs. See {AUDIT.relative_to(ROOT)}.")


if __name__ == "__main__":
    prepare()
