"""Format the assessment report from experiment metrics and contribution records."""

from .monitoring import MAX_FAR_INCREASE, MAX_HELDOUT_FAR
from .prepare_dataset import FAULTS


def experiment_summary(metrics, config, contributions):
    """Summarise both alarm rules and qualify the results using the saved evidence."""
    def percent(value):
        return f"{100 * value:.2f}%"

    def outcome(row):
        if row["missed_detection"]:
            return "Missed"
        return f"{row['delay_samples']} ({row['delay_minutes']} min)"

    normal = {row["model"]: row for row in metrics if row["fault_id"] == 0 and row["rule"] == "single"}
    pca_far, dpca_far = (normal[name]["far"] for name in ("PCA", "DPCA"))
    far_change = dpca_far - pca_far
    accepted = dpca_far <= MAX_HELDOUT_FAR and far_change <= MAX_FAR_INCREASE
    primary = {(row["fault_id"], row["model"]): row for row in metrics if row["rule"] == "single"}
    lines = [
        "# Static PCA versus Dynamic PCA", "",
        f"On the held-out normal test, PCA signaled {normal['PCA']['false_alarm_samples']}/"
        f"{normal['PCA']['normal_samples']} samples ({percent(pca_far)}) and DPCA signaled "
        f"{normal['DPCA']['false_alarm_samples']}/{normal['DPCA']['normal_samples']} "
        f"({percent(dpca_far)}). DPCA changed FAR by {100 * far_change:+.2f} percentage points and "
        f"{'met' if accepted else 'exceeded at least one of'} the approved limits of 5% absolute FAR "
        "and an increase of at most 1 percentage point. Both limits apply per sample.", "",
        "| Fault | PCA pre-fault FAR | DPCA pre-fault FAR | PCA FDR | DPCA FDR | PCA first-alarm delay, samples (min) | DPCA first-alarm delay, samples (min) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for fault in FAULTS:
        pca, dpca = primary[fault, "PCA"], primary[fault, "DPCA"]
        lines.append(f"| {fault} | {percent(pca['far'])} | {percent(dpca['far'])} | {percent(pca['fdr'])} | "
                     f"{percent(dpca['fdr'])} | {outcome(pca)} | {outcome(dpca)} |")

    def fault_list(faults):
        labels = [str(fault) for fault in faults]
        return " and ".join((", ".join(labels[:-1]), labels[-1])) if len(labels) > 1 else next(iter(labels), "none")

    higher = [fault for fault in FAULTS if primary[fault, "DPCA"]["fdr"] > primary[fault, "PCA"]["fdr"]]
    lower = [fault for fault in FAULTS if primary[fault, "DPCA"]["fdr"] < primary[fault, "PCA"]["fdr"]]
    tied = [fault for fault in FAULTS if primary[fault, "DPCA"]["fdr"] == primary[fault, "PCA"]["fdr"]]
    paired = [fault for fault in FAULTS if all(not primary[fault, model]["missed_detection"]
                                               for model in ("PCA", "DPCA"))]
    earlier = [fault for fault in paired if primary[fault, "DPCA"]["delay_samples"] <
               primary[fault, "PCA"]["delay_samples"]]
    later = [fault for fault in paired if primary[fault, "DPCA"]["delay_samples"] >
             primary[fault, "PCA"]["delay_samples"]]
    sensitivity = {(row["fault_id"], row["model"]): row for row in metrics if row["rule"] == "three_consecutive"}
    mean_fdr = {
        name: sum(primary[fault, name]["fdr"] for fault in FAULTS) / len(FAULTS)
        for name in ("PCA", "DPCA")
    }
    episode_lengths = {
        (row["fault_id"], row["model"]): row["episode_end_index"] - row["episode_start_index"] + 1
        for row in contributions
    }
    lines.extend([
        "", f"DPCA had higher FDR for faults {fault_list(higher)}, equal FDR for {fault_list(tied)}, "
        f"and lower FDR for {fault_list(lower)}. The descriptive mean across the five faults was "
        f"{100 * mean_fdr['PCA']:.3f}% for PCA and {100 * mean_fdr['DPCA']:.3f}% for DPCA. "
        f"Among faults that both monitors flagged, DPCA first alarmed sooner for "
        f"{fault_list(earlier)} and later for {fault_list(later)}.", "",
        "## Fault 3", "",
    ])
    for name in ("PCA", "DPCA"):
        row = primary[3, name]
        length = episode_lengths.get((3, name))
        episode_text = ""
        if length is not None:
            episode_text = f" Its first alarm episode lasted {length} scored sample{'s' if length != 1 else ''}."
        lines.append(
            f"- {name} flagged {row['false_alarm_samples']}/{row['normal_samples']} pre-fault samples "
            f"({percent(row['far'])}) and {row['post_fault_alarm_samples']}/{row['post_fault_samples']} "
            f"post-fault samples ({percent(row['fdr'])}). First-alarm delay was "
            f"{row['delay_samples']} samples ({row['delay_minutes']} min).{episode_text}"
        )
    sustained_pca, sustained_dpca = (sensitivity[3, name] for name in ("PCA", "DPCA"))
    dpca_sensitivity = ("DPCA missed fault 3" if sustained_dpca["missed_detection"]
                        else f"DPCA first alarmed after {sustained_dpca['delay_minutes']} min")
    lines.extend([
        "", "Both monitors flagged a smaller fraction of samples after onset than before it. "
        "A chance crossing is plausible. The shorter DPCA delay provides weak evidence of detection. "
        "With three consecutive exceedances, "
        f"PCA flagged {sustained_pca['post_fault_alarm_samples']}/{sustained_pca['post_fault_samples']} "
        f"post-fault samples, with a delay of {sustained_pca['delay_minutes']:,} min, and "
        f"{dpca_sensitivity}.", "", "## Three-consecutive sensitivity", "",
        "| Run | PCA FAR | DPCA FAR | PCA FDR | DPCA FDR | PCA first-alarm delay, samples (min) | DPCA first-alarm delay, samples (min) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for fault in (0, *FAULTS):
        pca, dpca = sensitivity[fault, "PCA"], sensitivity[fault, "DPCA"]
        if fault:
            lines.append(f"| Fault {fault} | {percent(pca['far'])} | {percent(dpca['far'])} | "
                         f"{percent(pca['fdr'])} | {percent(dpca['fdr'])} | {outcome(pca)} | {outcome(dpca)} |")
        else:
            lines.append(f"| Normal test | {percent(pca['far'])} | {percent(dpca['far'])} | n/a | n/a | n/a | n/a |")

    lines.extend(["", "## Fixed protocol", "",
                  "PCA used 350 normal fitting rows and DPCA used 348 lagged rows from that same block. "
                  "Both retained the minimum components reaching 90% of fitting variance. DPCA used the current "
                  "observation and two earlier observations, with windows confined to each partition or run. "
                  "Both monitors scored the final 148 normal calibration timestamps and the same 958 timestamps per test run.", "",
                  "The joint score is `max(T² / rT², Q / rQ)`, where each `r` is the fitting-only 95th percentile "
                  "of that statistic. Each model uses the `(n - floor(0.01*n))`-th smallest normal calibration score "
                  "as its threshold and signals on a strict exceedance. At n = 148 this is the second-largest score. "
                  "One exceedance gives 0.676% observed calibration FAR. Serial dependence and the small "
                  "calibration tail limit the precision of the nominal 1% operating point. The held-out FARs "
                  "above are measured separately. Per-statistic lines on the timeline are "
                  "this joint threshold multiplied by the respective fitting reference. Crossing either line signals "
                  "a primary alarm. The three-consecutive sensitivity rule uses the same thresholds and signals "
                  "at the third and each subsequent consecutive exceedance without backdating. At the start "
                  "of each run, the first two scored timestamps count as clear while alarm history fills. "
                  "They remain in the rate denominators. The two raw lag warm-up rows are excluded.", "",
                  "Fault-run denominators are 158 pre-fault and 800 post-fault timestamps. Detection delay counts "
                  "the steps after zero-based index 160 to the first eligible post-onset alarm, multiplied by 3 "
                  "for minutes. An alarm episode can persist across onset. The CSV flags an active alarm at the last "
                  "pre-fault timestamp, which helps interpret an apparent immediate detection. Blank delay fields "
                  "accompany explicit misses when no post-onset alarm occurs. FAR and FDR count flagged samples, "
                  "so one contiguous alarm episode can contribute multiple counts.", "", "## Recorded runtime and calibration", "",
                  "| Model | Components | Observed normal calibration FAR | Fit (ms) | Calibrate (ms) | Monitor six tests (ms) |",
                  "|---|---:|---:|---:|---:|---:|"])
    for name, fitted in config["models"].items():
        total = sum(row["monitoring_seconds_shared_between_rules"] for row in metrics
                    if row["model"] == name and row["rule"] == "single")
        lines.append(f"| {name} | {fitted['retained_components']} | {fitted['calibration_exceedance_samples']}/"
                     f"{fitted['calibration_samples_scored']} ({percent(fitted['calibration_far_observed'])}) | "
                     f"{1000 * fitted['training_seconds']:.3f} | {1000 * fitted['calibration_seconds']:.3f} | "
                     f"{1000 * total:.3f} |")
    lines.extend(["", "The monitoring timer covers batch lagging, scaling, projection, score calculation and both "
                  "alarm rules. It excludes file loading, metrics and plotting. The per-run time is shared between rules. "
                  "Single-run CPU timings can vary with machine load and do not measure streaming latency.", "",
                  "## Interpretation and limits", "",
                  "The contribution figures retrospectively average squared standardized residuals over the first "
                  "contiguous post-onset primary alarm episode. They use scores after the first alarm when an episode "
                  "continues. Each panel gives its inclusive indices and sample count, which can differ across "
                  "monitors. DPCA squares residuals before summing "
                  "across lags. The plots show the six largest of 52 variable shares of mean Q/SPE. Larger shares indicate "
                  "poorer reconstruction in the corresponding episode. Causal fault attribution requires separate evidence.", "",
                  "Results describe the five selected fault trajectories and one simulator operating mode. The held-out "
                  "normal test is a separate file with undocumented seed independence. Serial dependence and one run per "
                  "fault limit generalization. Lagged features, model dimension and observed operating points all differ, "
                  "so this compares two complete monitoring pipelines. Plant use would require validation across "
                  "operating conditions, independent runs and real-time alarm handling.", "",
                  "See the project README for preparation, execution and comparison instructions. "
                  "See `model_configuration.json`, `metrics.csv`, `contributions.csv` and `run_log.txt` for numerical evidence.", ""])
    return "\n".join(lines)
