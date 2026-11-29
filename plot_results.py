"""Plots the results collected by run_tests.py.

Usage: python plot_results.py [results_dir]

Saves three PNGs into the results directory:
    accuracy_goodput.png   character accuracy and goodput vs tone time
    success_vs_length.png  whole-message success rate vs message length, with the (1 - p)^n model
    cents_error.png        pitch error of received tones vs tone time
"""
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import NullFormatter


def set_tone_time_axis(ax, tone_times):
    """Log x axis labelled with the tone times actually measured."""
    ax.set_xscale("log")
    ax.set_xticks(tone_times, [f"{t:g}" for t in tone_times])
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.set_xlabel("Tone time (s)")


def plot_accuracy_goodput(runs, out):
    fig, (ax_acc, ax_gp) = plt.subplots(2, 1, sharex=True, figsize=(8, 8))
    for conditions, df in runs.groupby("conditions"):
        by_time = df.groupby("tone_time")
        acc = by_time["char_accuracy"]
        goodput = by_time["goodput_bps"]
        ceiling = by_time["payload_bitrate_bps"].mean()

        line = ax_acc.errorbar(acc.mean().index, acc.mean() * 100, yerr=acc.std().fillna(0) * 100,
                               marker="o", capsize=3, label=conditions)
        color = line[0].get_color()
        ax_gp.errorbar(goodput.mean().index, goodput.mean(), yerr=goodput.std().fillna(0),
                       marker="o", capsize=3, color=color, label=f"{conditions}: goodput")
        ax_gp.plot(ceiling.index, ceiling, "--", color=color, alpha=0.6,
                   label=f"{conditions}: payload bit rate (if error-free)")

    ax_acc.set_title("Accuracy and goodput vs tone time (mean ± std)")
    ax_acc.set_ylabel("Character accuracy (%)")
    ax_acc.set_ylim(0, 105)
    ax_gp.set_ylabel("bit/s")
    set_tone_time_axis(ax_gp, sorted(runs["tone_time"].unique()))
    for ax in (ax_acc, ax_gp):
        ax.grid(True, alpha=0.3)
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "accuracy_goodput.png", dpi=150)


def plot_success_vs_length(runs, out):
    synced = runs[runs["synced"] == 1]  # missed start tones are a different failure mode
    if synced.empty:
        print("No synced runs, skipping success_vs_length.png")
        return

    fig, ax = plt.subplots(figsize=(8, 5))
    lengths = np.arange(1, synced["n_chars"].max() + 1)
    for (conditions, tone_time), df in synced.groupby(["conditions", "tone_time"]):
        errors = (df["char_substitutions"] + df["char_deletions"] + df["char_insertions"]).sum()
        p = min(1.0, errors / df["n_chars"].sum())  # per-character error rate
        by_length = df.groupby("n_chars")["exact"].agg(["mean", "size"])

        label = f"{tone_time:g} s" + ("" if conditions == "default" else f", {conditions}")
        points = ax.scatter(by_length.index, by_length["mean"] * 100, s=15 + 10 * by_length["size"],
                            alpha=0.7, label=f"{label}: measured")
        ax.plot(lengths, (1 - p) ** lengths * 100, color=points.get_facecolor()[0][:3],
                label=f"{label}: model, p = {p:.3f}")

    ax.set_title("Whole-message success vs length (synced runs; dot size = number of runs)")
    ax.set_xlabel("Message length (characters)")
    ax.set_ylabel("Messages received exactly (%)")
    ax.set_ylim(-5, 105)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "success_vs_length.png", dpi=150)


def plot_cents(symbols, out):
    data = symbols[symbols["op"].isin(["match", "sub"])].dropna(subset=["cents_error"])
    if data.empty:
        print("No received tones, skipping cents_error.png")
        return

    groups = list(data.groupby("conditions"))
    fig, axes = plt.subplots(1, len(groups), figsize=(max(7, 5 * len(groups)), 5),
                             sharey=True, squeeze=False)
    for ax, (conditions, df) in zip(axes[0], groups):
        times = sorted(df["tone_time"].unique())
        ax.boxplot([df.loc[df["tone_time"] == t, "cents_error"] for t in times])
        ax.set_xticks(range(1, len(times) + 1), [f"{t:g}" for t in times])
        for limit in (-50, 50):
            ax.axhline(limit, color="red", linestyle="--", linewidth=1)
        ax.set_title(conditions)
        ax.set_xlabel("Tone time (s)")
        ax.set_ylim(-150, 150)
        ax.grid(True, axis="y", alpha=0.3)
    axes[0][0].set_ylabel("Pitch error vs sent tone (cents)")
    fig.suptitle("Pitch error of received tones (red = ±50 cents decision boundary, "
                 "values beyond ±150 not shown)", fontsize=10)
    fig.tight_layout()
    fig.savefig(out / "cents_error.png", dpi=150)


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "results")
    runs = pd.read_csv(out / "runs.csv")
    symbols = pd.read_csv(out / "symbols.csv")
    for df in (runs, symbols):
        df["conditions"] = df["conditions"].fillna("default").astype(str)

    plot_accuracy_goodput(runs, out)
    plot_success_vs_length(runs, out)
    plot_cents(symbols, out)
    print(f"Plots saved to {out.resolve()}")
    plt.show()


if __name__ == "__main__":
    main()
