# Static PCA versus Dynamic PCA

On the held-out normal test, PCA signaled 27/958 samples (2.82%) and DPCA signaled 6/958 (0.63%). DPCA changed FAR by -2.19 percentage points and met the approved limits of 5% absolute FAR and an increase of at most 1 percentage point. Both limits apply per sample.

| Fault | PCA pre-fault FAR | DPCA pre-fault FAR | PCA FDR | DPCA FDR | PCA first-alarm delay, samples (min) | DPCA first-alarm delay, samples (min) |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 1.27% | 0.00% | 99.75% | 99.75% | 2 (6 min) | 2 (6 min) |
| 3 | 12.03% | 2.53% | 3.50% | 1.25% | 53 (159 min) | 5 (15 min) |
| 4 | 3.16% | 0.00% | 99.25% | 100.00% | 0 (0 min) | 0 (0 min) |
| 13 | 1.90% | 1.27% | 95.12% | 95.12% | 37 (111 min) | 39 (117 min) |
| 14 | 1.27% | 2.53% | 99.88% | 100.00% | 1 (3 min) | 0 (0 min) |

DPCA had higher FDR for faults 4 and 14, equal FDR for 1 and 13, and lower FDR for 3. The descriptive mean across the five faults was 79.500% for PCA and 79.225% for DPCA. Among faults that both monitors flagged, DPCA first alarmed sooner for 3 and 14 and later for 13.

## Fault 3

- PCA flagged 19/158 pre-fault samples (12.03%) and 28/800 post-fault samples (3.50%). First-alarm delay was 53 samples (159 min). Its first alarm episode lasted 1 scored sample.
- DPCA flagged 4/158 pre-fault samples (2.53%) and 10/800 post-fault samples (1.25%). First-alarm delay was 5 samples (15 min). Its first alarm episode lasted 1 scored sample.

Both monitors flagged a smaller fraction of samples after onset than before it. A chance crossing is plausible. The shorter DPCA delay provides weak evidence of detection. With three consecutive exceedances, PCA flagged 1/800 post-fault samples, with a delay of 1,617 min, and DPCA missed fault 3.

## Three-consecutive sensitivity

| Run | PCA FAR | DPCA FAR | PCA FDR | DPCA FDR | PCA first-alarm delay, samples (min) | DPCA first-alarm delay, samples (min) |
|---|---:|---:|---:|---:|---:|---:|
| Normal test | 0.00% | 0.00% | n/a | n/a | n/a | n/a |
| Fault 1 | 0.00% | 0.00% | 99.50% | 99.50% | 4 (12 min) | 4 (12 min) |
| Fault 3 | 3.80% | 0.00% | 0.12% | 0.00% | 539 (1617 min) | Missed |
| Fault 4 | 0.00% | 0.00% | 97.50% | 99.75% | 2 (6 min) | 2 (6 min) |
| Fault 13 | 0.00% | 0.00% | 94.62% | 94.88% | 43 (129 min) | 41 (123 min) |
| Fault 14 | 0.00% | 0.00% | 99.62% | 99.75% | 3 (9 min) | 2 (6 min) |

## Fixed protocol

PCA used 350 normal fitting rows and DPCA used 348 lagged rows from that same block. Both retained the minimum components reaching 90% of fitting variance. DPCA used the current observation and two earlier observations, with windows confined to each partition or run. Both monitors scored the final 148 normal calibration timestamps and the same 958 timestamps per test run.

The joint score is `max(T² / rT², Q / rQ)`, where each `r` is the fitting-only 95th percentile of that statistic. Each model uses the `(n - floor(0.01*n))`-th smallest normal calibration score as its threshold and signals on a strict exceedance. At n = 148 this is the second-largest score. One exceedance gives 0.676% observed calibration FAR. Serial dependence and the small calibration tail limit the precision of the nominal 1% operating point. The held-out FARs above are measured separately. Per-statistic lines on the timeline are this joint threshold multiplied by the respective fitting reference. Crossing either line signals a primary alarm. The three-consecutive sensitivity rule uses the same thresholds and signals at the third and each subsequent consecutive exceedance without backdating. At the start of each run, the first two scored timestamps count as clear while alarm history fills. They remain in the rate denominators. The two raw lag warm-up rows are excluded.

Fault-run denominators are 158 pre-fault and 800 post-fault timestamps. Detection delay counts the steps after zero-based index 160 to the first eligible post-onset alarm, multiplied by 3 for minutes. An alarm episode can persist across onset. The CSV flags an active alarm at the last pre-fault timestamp, which helps interpret an apparent immediate detection. Blank delay fields accompany explicit misses when no post-onset alarm occurs. FAR and FDR count flagged samples, so one contiguous alarm episode can contribute multiple counts.

## Recorded runtime and calibration

| Model | Components | Observed normal calibration FAR | Fit (ms) | Calibrate (ms) | Monitor six tests (ms) |
|---|---:|---:|---:|---:|---:|
| PCA | 31 | 1/148 (0.68%) | 7.009 | 0.235 | 6.726 |
| DPCA | 63 | 1/148 (0.68%) | 6.218 | 0.343 | 20.824 |

The monitoring timer covers batch lagging, scaling, projection, score calculation and both alarm rules. It excludes file loading, metrics and plotting. The per-run time is shared between rules. Single-run CPU timings can vary with machine load and do not measure streaming latency.

## Interpretation and limits

The contribution figures retrospectively average squared standardized residuals over the first contiguous post-onset primary alarm episode. They use scores after the first alarm when an episode continues. Each panel gives its inclusive indices and sample count, which can differ across monitors. DPCA squares residuals before summing across lags. The plots show the six largest of 52 variable shares of mean Q/SPE. Larger shares indicate poorer reconstruction in the corresponding episode. Causal fault attribution requires separate evidence.

Results describe the five selected fault trajectories and one simulator operating mode. The held-out normal test is a separate file with undocumented seed independence. Serial dependence and one run per fault limit generalization. Lagged features, model dimension and observed operating points all differ, so this compares two complete monitoring pipelines. Plant use would require validation across operating conditions, independent runs and real-time alarm handling.

See the project README for preparation, execution and comparison instructions. See `model_configuration.json`, `metrics.csv`, `contributions.csv` and `run_log.txt` for numerical evidence.
