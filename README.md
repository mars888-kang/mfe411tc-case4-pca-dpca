# Tennessee Eastman PCA and DPCA comparison

The fixed Route A experiment asks whether lag-2 Dynamic PCA improves fault monitoring while keeping false alarms within predefined limits. It compares static PCA and DPCA on a held-out normal run and five simulated faults. See the [experiment summary](outputs/experiment_summary.md) and [dataset audit](outputs/DATASET_AUDIT.md).

## Installation

Run from the repository root in PowerShell. The recorded environment used Windows and 64-bit CPython 3.14.4, with package versions pinned in [requirements.txt](requirements.txt). Use the full path to the installed Python executable if it is absent from PATH.

```powershell
python -m venv .venv
$experimentPython = ".\.venv\Scripts\python.exe"
& $experimentPython -m pip install -r requirements.txt
```

## Dataset acquisition

The classic Tennessee Eastman simulation files come from the [pinned Braatz mirror](https://github.com/camaramm/tennessee-eastman-profBraatz/tree/0643318858ce7c87292bd59820b459e12a13d009). Save the seven required files and the upstream licence directly to disk to preserve the original line endings.

```powershell
$revision = "0643318858ce7c87292bd59820b459e12a13d009"
$source = "https://raw.githubusercontent.com/camaramm/tennessee-eastman-profBraatz/$revision"
New-Item -ItemType Directory -Path "data/raw/braatz" -Force | Out-Null
foreach ($file in @("LICENSE", "d00.dat", "d00_te.dat", "d01_te.dat", "d03_te.dat", "d04_te.dat", "d13_te.dat", "d14_te.dat")) {
    Invoke-WebRequest -Uri "$source/$file" -OutFile "data/raw/braatz/$file"
}
```

Preparation checks the original bytes against fixed SHA-256 digests before writing the prepared CSVs and dataset manifest. Keep source files, prepared observations, local environments and private coursework materials outside version control.

## Execution

Use the experiment runner to prepare the pinned inputs and reproduce the comparison in a fresh output directory. The run refuses an output directory that already contains a run log. Once verified CSVs have been prepared, the same entry point also accepts runs without `--prepare`.

```powershell
$candidate = Join-Path ([IO.Path]::GetTempPath()) ("mfe411tc-repeat-" + [guid]::NewGuid())
& $experimentPython -m src.run_experiment --prepare --output-dir $candidate
```

## Configuration

| Setting | Frozen value |
|---|---|
| Observations and faults | 52 features on a 3-minute grid. Faults 1, 3, 4, 13 and 14. |
| Chronological split | Normal fitting indices 0–349 and calibration indices 350–499. Both models score calibration indices 352–499 and test indices 2–959. |
| Models | Fit-only standardisation and full-SVD PCA. Retain the fewest components reaching 90% of fitting variance. DPCA includes the present and two past observations within each block. |
| Joint alarm | Maximum of T² and Q after division by their separate fitting-only 95th-percentile references. Use the second-largest of 148 normal calibration scores as each model's cutoff for the nominal 1% FAR. |
| Decisions | One strict exceedance for the primary rule. Three consecutive exceedances for sensitivity. The held-out DPCA limits are 5% absolute FAR and an increase of at most 1 percentage point over PCA. |
| Onset and computation | Index 160 marks fault injection. Deterministic full SVD uses one CPU thread and requires no random seed. |

[Model configuration](outputs/model_configuration.json) records the exact data digests, feature order, settings, software versions and calibration results.

## Outputs

| Output | Contents |
|---|---|
| `metrics.csv` | Normal and pre-fault FAR, FDR, first-alarm delay, misses and measured monitoring times for both models and rules. |
| `contributions.csv` | Physical-variable Q contributions during the first post-onset primary alarm episode. |
| `model_configuration.json` | Fitting, calibration and reproducibility details. |
| `experiment_summary.md` and `run_log.txt` | Results with interpretation and a record of the execution. |
| `figures/` | 14 PNGs for variance, alarm rates, delays, fault timelines and contributions. |

The reference artefacts are in `outputs/`. The [traceability table](TRACEABILITY.md) maps report metrics and all figures to their generating functions.

## Testing and comparison

After preparing the data through the execution command, run the full test suite and compare the fresh results against the frozen reference.

```powershell
& $experimentPython -m pytest -q
& $experimentPython -m src.verify_results outputs $candidate
```

The comparison reads both directories and checks metrics, model configuration and contributions exactly, with measured runtimes excluded. Use the recorded environment when checking exact numerical repeatability. The original [run log](outputs/run_log.txt) records the first verification.

On 13 December 2026, a clean export of the staged assessment code ran with the recorded Windows CPython 3.14.4 environment and verified local copies of all pinned source files. All nine tests passed. The 24 metric rows, 520 contribution rows and model settings matched, with timings excluded. The data manifest matched and all 14 PNG figures were byte-identical. All 23 dependency pins matched the installed versions and `pip check` passed.

## Limitations

The five selected faults have one simulated trajectory each. Serial dependence and 148 calibration scores limit inference about the nominal false-alarm target. Timing measures batch processing on the recorded environment. The contribution figures describe reconstruction error retrospectively, and require independent process evidence for causal interpretation.
