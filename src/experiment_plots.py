"""Generate the fixed experiment figures from recorded scores and metrics."""

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np

from .monitoring import MAX_HELDOUT_FAR, RETAINED_VARIANCE
from .prepare_dataset import FAULT_ONSET_INDEX, SAMPLE_MINUTES


COLORS = {"PCA": "#285683", "DPCA": "#a64d20"}


def save(fig, directory, filename):
    """Write the PNG and release the figure before processing the next run."""
    fig.savefig(directory / filename, dpi=160, facecolor="white")
    plt.close(fig)


def comparison_figures(directory, models, metrics, faults):
    """Plot cumulative fitting variance and primary alarm comparisons."""
    fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
    for name, fitted in models.items():
        cumulative = fitted["configuration"]["cumulative_explained_variance_ratio"]
        retained = fitted["monitor"].retained
        ax.plot(np.arange(1, len(cumulative) + 1), np.array(cumulative) * 100,
                color=COLORS[name], label=f"{name} ({retained} retained)")
        ax.scatter(retained, cumulative[retained - 1] * 100, color=COLORS[name], zorder=3)
    ax.axhline(RETAINED_VARIANCE * 100, color="0.4", linestyle="--", label="90% target")
    ax.set(xlabel="Number of components", ylabel="Cumulative explained variance (%)",
           title="Normal fitting explained variance", ylim=(0, 104))
    ax.legend()
    save(fig, directory, "explained_variance.png")

    alarm_comparison_figures(directory, metrics, faults)


def alarm_comparison_figures(directory, metrics, faults):
    """Draw the FAR, FDR and first-alarm delay comparisons from metric rows."""
    primary = {(row["model"], row["fault_id"]): row for row in metrics if row["rule"] == "single"}
    for key, fault_ids, filename, ylabel, scale, title in (
        ("fdr", faults, "fault_detection_rate.png", "Post-fault alarm rate per sample (%)", 100,
         "Detection rate by fault"),
        ("far", (0, *faults), "false_alarm_rate.png", "False-alarm rate per sample (%)", 100,
         "False alarms in normal and pre-fault samples"),
        ("delay_minutes", faults, "detection_delay.png", "Delay to first alarm (min)", 1,
         "First post-onset alarm by fault"),
    ):
        fig, ax = plt.subplots(figsize=(8.4, 4.4), layout="constrained")
        positions = np.arange(len(fault_ids))
        for name, offset in (("PCA", -0.18), ("DPCA", 0.18)):
            values = [primary[name, fault][key] for fault in fault_ids]
            heights = [np.nan if value is None else value * scale for value in values]
            bars = ax.bar(positions + offset, heights, 0.34, label=name, color=COLORS[name])
            if key == "fdr":
                counts = [str(primary[name, fault]["post_fault_alarm_samples"]) for fault in fault_ids]
                ax.bar_label(bars, labels=counts, padding=3, fontsize=8, color=COLORS[name])
            if key == "delay_minutes":
                for x, value in zip(positions + offset, values, strict=True):
                    label = "Missed" if value is None else str(value)
                    y = 0 if value is None else value
                    ax.annotate(label, (x, y), xytext=(0, 4), textcoords="offset points",
                                ha="center", fontsize=8, color=COLORS[name])
                ax.margins(y=0.16)
        if key == "far":
            ax.hlines(MAX_HELDOUT_FAR * 100, -0.45, 0.45, color="0.3", linestyle="--",
                      label="Normal-run limit")
        if key == "fdr":
            ax.set_ylim(0, 113)
            ax.set_xlabel("Bar labels give alarm counts out of 800 post-fault samples")
            ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1))
        else:
            ax.legend(loc="best")
        ax.set(title=title, ylabel=ylabel, xticks=positions,
               xticklabels=[f"Fault {fault}" if fault else "Normal test" for fault in fault_ids])
        save(fig, directory, filename)


def fault_timeline(directory, fault, indices, results):
    """Plot both statistics against alarm limits and the known fault onset."""
    fig, axes = plt.subplots(2, 2, figsize=(11, 6.8), sharex=True, layout="constrained")
    minutes = indices * SAMPLE_MINUTES
    onset_minutes = FAULT_ONSET_INDEX * SAMPLE_MINUTES
    for row, (name, result) in zip(axes, results.items(), strict=True):
        scores, limits, first = result
        outcome = "missed" if first is None else f"{(first - FAULT_ONSET_INDEX) * SAMPLE_MINUTES} min after onset"
        for ax, series, limit, statistic in zip(row, (scores.t2, scores.q), limits, ("T²", "Q/SPE"), strict=True):
            ax.axvspan(onset_minutes, minutes[-1], color="#f2d1a6", alpha=0.40, label="Fault active")
            ax.plot(minutes, series, linewidth=0.85, color=COLORS[name], label=statistic)
            ax.axhline(limit, color="0.23", linestyle="--", linewidth=0.9, label="Joint alarm limit")
            if first is not None:
                location = int(np.searchsorted(indices, first))
                ax.axvline(first * SAMPLE_MINUTES, color="#54266f", linestyle=":", linewidth=1.1)
                ax.scatter(first * SAMPLE_MINUTES, series[location], color="#54266f", s=20,
                           zorder=4, label="First post-onset joint alarm")
            ax.set(yscale="symlog", title=f"{name} {statistic} ({outcome})", ylabel=statistic)
    axes[0, 0].legend(loc="best", fontsize=8)
    for ax in axes[-1]:
        ax.set_xlabel("Minutes from first observation")
    fig.suptitle(f"Fault {fault} monitoring timeline")
    save(fig, directory, f"fault_{fault:02d}_timeline.png")


def contribution_figure(directory, fault, contributions, descriptions):
    """Show the six largest Q shares in each model's first post-onset episode."""
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), layout="constrained")
    for ax, (name, rows) in zip(axes, contributions.items(), strict=True):
        if not rows:
            ax.text(0.5, 0.5, "Missed detection", ha="center", va="center", transform=ax.transAxes)
            ax.set_axis_off()
            ax.set_title(name)
            continue
        top = sorted(rows, key=lambda item: item["share_of_mean_q"])[-6:]
        labels = [f"{row['feature']}  {descriptions[row['feature']]}" for row in top]
        ax.barh(labels, [100 * row["share_of_mean_q"] for row in top], color=COLORS[name])
        start = rows[0]["episode_start_index"]
        end = rows[0]["episode_end_index"]
        count = end - start + 1
        ax.set(xlabel="Share of mean Q/SPE (%)",
               title=f"{name}\nIndices {start}–{end} ({count} sample{'s' if count != 1 else ''})")
        ax.tick_params(axis="y", labelsize=8)
    fig.suptitle(f"Fault {fault} retrospective Q contributions\nTop 6 of 52 variables in the first post-onset alarm episode")
    # Match the release render, which checked the constrained layout before saving.
    fig.canvas.draw()
    save(fig, directory, f"fault_{fault:02d}_contributions.png")
