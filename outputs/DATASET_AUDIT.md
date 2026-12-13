# Tennessee Eastman Process dataset audit

Audit date 2026-12-13. Scope covers the classic simulated normal training and test runs and fault test runs 1, 3, 4, 13, and 14.

## Provenance and permitted use

- Source is the public `camaramm/tennessee-eastman-profBraatz` repository at revision `0643318858ce7c87292bd59820b459e12a13d009` dated 2019-05-17. The release credits Russell, Chiang, and Braatz for the closed-loop simulation and Downs and Vogel for the original process model. [Pinned upstream release](https://github.com/camaramm/tennessee-eastman-profBraatz/tree/0643318858ce7c87292bd59820b459e12a13d009) · [Original process paper](https://doi.org/10.1016/0098-1354(93)80018-I)
- The release bundles the data with an Illinois/NCSA license and lists no separate data-use restriction for these files. The permission notice allows use and sets notice-retention and non-endorsement conditions. Local academic analysis uses this bundled release. The original license and README are preserved beside the inputs in `data/raw/braatz/`. [Pinned license](https://github.com/camaramm/tennessee-eastman-profBraatz/blob/0643318858ce7c87292bd59820b459e12a13d009/LICENSE) · [Pinned README](https://github.com/camaramm/tennessee-eastman-profBraatz/blob/0643318858ce7c87292bd59820b459e12a13d009/README.md)
- The selected files were extracted as raw Git blobs from the pinned commit and checked against the commit's blob IDs. The [machine-readable manifest](dataset_manifest.json) includes file byte counts, raw and prepared SHA-256 checksums, source URLs, orientation, label counts, and feature order. The supplied `datasets_and_repositories` and `te_notes` materials corroborate the dataset selection and schema. The user's brief governs scope.

## Observed data

| Source file | Run | Raw shape | Prepared feature shape | Normal / fault-active rows | Missing / infinite |
|---|---|---|---|---|---|
| `d00.dat` | Normal training | 52 × 500 | 500 × 52 | 500 / 0 | 0 / 0 |
| `d00_te.dat` | Normal test | 960 × 52 | 960 × 52 | 960 / 0 | 0 / 0 |
| `d01_te.dat` | Fault 1, step in A/C feed ratio with B composition held fixed | 960 × 52 | 960 × 52 | 160 / 800 | 0 / 0 |
| `d03_te.dat` | Fault 3, step in D feed temperature | 960 × 52 | 960 × 52 | 160 / 800 | 0 / 0 |
| `d04_te.dat` | Fault 4, step in reactor cooling-water inlet temperature | 960 × 52 | 960 × 52 | 160 / 800 | 0 / 0 |
| `d13_te.dat` | Fault 13, slow drift in reaction kinetics | 960 × 52 | 960 × 52 | 160 / 800 | 0 / 0 |
| `d14_te.dat` | Fault 14, sticking reactor cooling-water valve | 960 × 52 | 960 × 52 | 160 / 800 | 0 / 0 |

The raw files are headerless whitespace-delimited tables. `d00.dat` stores variables along rows, so preparation transposes it and retains all 500 samples in sequence. The README's general statement of 480 training rows conflicts with the pinned file. The other six runs already have observations along rows. All 325,520 selected feature values parsed as finite numbers. Every feature varied within each audited run. Preparation preserves the input values and ordering without imputation, scaling, or row filtering. [Upstream feature and disturbance definitions](https://github.com/camaramm/tennessee-eastman-profBraatz/blob/0643318858ce7c87292bd59820b459e12a13d009/README.md)

Prepared features follow the source order of 41 measurements (`xmeas_01`–`xmeas_41`) and 11 manipulated variables (`xmv_01`–`xmv_11`). The simulator's `XMV(12)` agitator speed is outside the release's observation vector. The [variable dictionary](../config/variables.csv) records each included variable's physical definition, units and, for composition analyzers, sampling period and dead time. Raw values for the manipulated variables are percent valve positions. Reactor-feed and purge-gas analyzer readings update on a 6-minute cadence, and the product analyzer updates every 15 minutes. These are analyzer cadences within the 3-minute dataset grid. [Downs and Vogel, Tables 3–5](https://users.abo.fi/khaggblo/RS/Downs.pdf)

## Time and onset convention

The files have no time or fault columns. The closed-loop driver outputs every 180 one-second steps. The published benchmark protocol specifies 3-minute observations and 160 normal observations followed by 800 with the programmed disturbance active in each fault test run. The prepared label switches at zero-based index 160, observation 161, with `elapsed_minutes = 480` on a grid relative to the first row. The label marks injection by benchmark convention, so observable effects can appear later, especially for drift. Under this indexing, a first alarm at index 160 has evaluation delay of 0 minutes. The normal test remains labeled normal throughout. No pair of test prefixes shared a same-index feature vector among their first 160 observations. The injection boundary comes from the published protocol. [Closed-loop driver](https://github.com/camaramm/tennessee-eastman-profBraatz/blob/0643318858ce7c87292bd59820b459e12a13d009/temain_mod.f#L365-L407) · [Sun et al. (2020), §4.1](https://web.mit.edu/braatzgroup/Sun_ComChemEng_2020a.pdf#page=8)

Each CSV begins with `sample_index`, `elapsed_minutes`, and `fault_active`. Those three fields are metadata and must be excluded from model inputs. The filename and manifest identify the run and fault ID. Use `python src/prepare_dataset.py` from the workspace with the project interpreter to regenerate the seven tables and manifest from `data/raw/braatz/`.

## Approved chronological fit and calibration split

| Role | Run | Zero-based indices | Observations |
|---|---|---|---|
| Fit scaler and PCA parameters | `normal_train.csv` | 0–349 | 350 |
| Calibrate alarm thresholds on normal scores | `normal_train.csv` | 350–499 | 150 before lag warm-up |
| Evaluate the frozen models and thresholds | `normal_test.csv` and five fault tests | 0–959 per run | 960 per run before lag warm-up |

The project owner approved the chronological 350/150 split. Both models use the first 350 observations as fitting input and the later block for calibration. Causal DPCA windows restart within each block and run. Both monitors score the same 148 calibration timestamps and 958 test timestamps per run after lag alignment. Fitting and calibration use the normal training file. The normal test and per-fault pre-injection periods assess false alarms. One calibration exceedance represents about 0.676 percentage points, and serial dependence limits how much can be inferred from counts. The release has one run per selected fault, so comparisons describe these benchmark runs. The approved nominal calibration target is 1%. On the normal test, the DPCA limits are 5% absolute FAR and an increase of at most 1 percentage point over static PCA.

## Supplemental checks against the Case 4 coursework brief

- Exact duplicate check across all 52 features found zero repeated rows within runs and zero exact matches across runs. This checks exact overlap. Nearby observations within a run can still be serially dependent, so chronological partitions and the planned lag-window boundaries remain important.
- A preliminary univariate outlier screen used outer fences of `Q1 - 3 × IQR` and `Q3 + 3 × IQR` calculated from the 350 normal fitting rows only. All 52 fitting IQRs were positive. No feature value fell outside the fences in the 350 fitting rows or 150 calibration rows. This screen covers marginal extremes in normal training. All rows were retained and test disturbances were used for evaluation.
- The six test runs contain 1,760 normal-labeled observations and 4,000 fault-active observations. Each fault run has 160 normal and 800 fault-active samples by benchmark design. The evaluation uses per-fault detection rate, delay and pre-injection false-alarm rate, plus false-alarm rate on the separate normal test run. The benchmark label proportions describe the simulated design. The source is a single simulated operating mode, the five faults were deliberately selected, and each fault has one trajectory. These constraints limit generalization to other runs, operating regimes and plants.
