"""Summary plots for conclusions, from runs.csv collected by run_tests.py.

Usage: python plot_summary.py [runs.csv] [--out plots]

Two data sets are told apart by the `conditions` label:
    set 1  physical conditions, tone time 0.1 s (everything at 0.1 s that is not loopback)
    set 2  loopback cable, protocol parameters ("loopback" in the label);
           "offset N" in the label = codec MIDI numbers shifted by N

Saves four PNGs:
    1_losses_by_conditions.png  where characters get lost under each physical condition
    2_goodput_vs_tone_time.png  loopback goodput vs tone time, one series per codec offset
    3_latency_breakdown.png     loopback latency split into sync, data and end-of-message wait
    4_efficiency.png            share of the theoretical bit rate that arrives as correct data
    5_human_vs_machine.png      a person playing the piano vs the best machine runs
                                (only if there are runs with "piano" or "human" in the label)
"""
import argparse
import re
import textwrap
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import NullFormatter, ScalarFormatter

BITS_PER_SYMBOL = 5      # 32 tones, one tone per character
START_TONE_FACTOR = 4    # start tone = 4 x tone time (constants.BROADCAST_START_TIME)
SET1_TONE_TIME = 0.1
HUMAN_KEYWORDS = "piano|human"  # runs played by a person belong to neither set

COLORS = {
    "goodput": "#2a9d8f", "sub": "#e76f51", "del": "#f4a261", "ins": "#e9c46a",
    "nosync": "#6c757d", "errors": "#e76f51", "overhead": "#adb5bd",
    "sync": "#8ecae6", "data": "#219ebc", "wait": "#ffb703",
}


def load(path):
    runs = pd.read_csv(path)
    runs["conditions"] = runs["conditions"].fillna("default").astype(str)
    runs["offset"] = runs["conditions"].str.extract(r"offset (\d+)", expand=False).fillna(0).astype(int)

    # recompute rates from raw counts so that every row uses the same bits per character
    # (older rows were stored with 7 bits per ASCII character)
    correct = runs["n_chars"] - runs["char_substitutions"] - runs["char_deletions"]
    runs["gross_bps"] = BITS_PER_SYMBOL / (runs["tone_time"] + runs["pause_time"])
    runs["effective_bps"] = runs["n_symbols"] * BITS_PER_SYMBOL / runs["duration_s"]
    runs["goodput_bps"] = correct * BITS_PER_SYMBOL / runs["duration_s"]

    # latency parts: start tone + its pause, the data tones, waiting for the final silence
    runs["sync_s"] = (START_TONE_FACTOR + 1) * runs["tone_time"]
    runs["data_s"] = runs["duration_s"] - runs["sync_s"]
    runs["wait_s"] = runs["latency_s"] - runs["duration_s"]

    is_loopback = runs["conditions"].str.contains("loopback", case=False)
    is_human = runs["conditions"].str.contains(HUMAN_KEYWORDS, case=False)
    set1 = runs[~is_loopback & ~is_human & np.isclose(runs["tone_time"], SET1_TONE_TIME)].copy()
    set2 = runs[is_loopback].copy()
    human = runs[is_human].copy()
    skipped = sorted(set(runs["conditions"]) - set(set1["conditions"]) - set(set2["conditions"])
                     - set(human["conditions"]))
    return set1, set2, human, skipped


def wrap(label, width=34):
    return "\n".join(textwrap.wrap(label, width))


def loss_table(set1):
    """Per condition: share of all sent characters lost to each error type."""
    rows = []
    for conditions, df in set1.groupby("conditions"):
        total = df["n_chars"].sum()
        synced = df[df["synced"] == 1]
        rows.append({
            "conditions": conditions,
            "sub": synced["char_substitutions"].sum() / total,
            "del": synced["char_deletions"].sum() / total,
            "ins": synced["char_insertions"].sum() / total,
            "nosync": df.loc[df["synced"] == 0, "n_chars"].sum() / total,
            "exact": df["exact"].mean(),
            "runs": len(df),
        })
    table = pd.DataFrame(rows)
    table["total"] = table[["sub", "del", "ins", "nosync"]].sum(axis=1)
    return table.sort_values("total").reset_index(drop=True)


def plot_losses(set1, out):
    table = loss_table(set1)
    fig, ax = plt.subplots(figsize=(10, 0.6 * len(table) + 1.8))
    y = np.arange(len(table))
    left = np.zeros(len(table))
    parts = [("sub", "substituted (wrong pitch)"), ("del", "deleted (missed or merged tones)"),
             ("ins", "inserted (extra tones)"), ("nosync", "whole message lost (no sync)")]
    for key, label in parts:
        ax.barh(y, table[key] * 100, left=left, color=COLORS[key], label=label)
        left += table[key] * 100

    for i, row in table.iterrows():
        ax.text(row["total"] * 100 + 1, i, f"{row['total']:.1%}   ({row['exact']:.0%} messages exact)",
                va="center", fontsize=8)
    ax.set_yticks(y, [wrap(c) for c in table["conditions"]], fontsize=8)
    ax.set_xlabel("Characters lost (% of all sent)")
    ax.set_xlim(0, 125)
    ax.set_title(f"Losses by physical conditions (tone time {SET1_TONE_TIME:g} s)")
    ax.grid(True, axis="x", alpha=0.3)
    ax.legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "1_losses_by_conditions.png", dpi=150)
    return table


def set_tone_time_axis(ax, times):
    ax.set_xscale("log")
    ax.set_xticks(times, [f"{t:g}" for t in times])
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.set_xlabel("Tone time T (s)")


def plot_goodput(set2, out):
    fig, ax = plt.subplots(figsize=(8, 5.5))
    times = sorted(set2["tone_time"].unique())

    t_line = np.geomspace(min(times) / 1.5, max(times) * 1.5, 100)
    ax.plot(t_line, BITS_PER_SYMBOL / (2 * t_line), "--", color="gray",
            label="theoretical bit rate, 5 bit / (T + pause)")

    markers = iter(["o", "s", "D", "^", "v"])
    for offset, df in set2.groupby("offset"):
        stats = df.groupby("tone_time")["goodput_bps"].agg(["mean", "min", "max"])
        accuracy = df.groupby("tone_time")["char_accuracy"].mean()
        err = [stats["mean"] - stats["min"], stats["max"] - stats["mean"]]
        ax.errorbar(stats.index, stats["mean"], yerr=err, marker=next(markers), markersize=7,
                    capsize=4, linestyle="-" if len(stats) > 1 else "none",
                    label=f"goodput, codec offset {offset:+d}" if offset else "goodput, original codec")
        # original codec labelled below its points, shifted codecs above, so labels don't collide
        text_offset = (10, -26) if offset == 0 else (10, 6)
        for t, gp in stats["mean"].items():
            ax.annotate(f"{gp:.0f} bit/s\n{accuracy[t]:.1%} acc.", (t, gp), textcoords="offset points",
                        xytext=text_offset, fontsize=8)

    set_tone_time_axis(ax, times)
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(ScalarFormatter())
    ax.set_ylabel("bit/s")
    ax.set_title("Loopback cable: goodput vs tone time (mean, bars = min–max)")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "2_goodput_vs_tone_time.png", dpi=150)


def plot_latency(set2, out):
    # latency does not depend on the codec offset, so all runs with the same T are pooled
    parts = set2.groupby("tone_time")[["sync_s", "data_s", "wait_s"]].mean().sort_index()
    fig, ax = plt.subplots(figsize=(8, 5))
    x = np.arange(len(parts))
    bottom = np.zeros(len(parts))
    labels = {"sync_s": "start tone + pause", "data_s": "data tones",
              "wait_s": "waiting for end-of-message silence"}
    colors = {"sync_s": COLORS["sync"], "data_s": COLORS["data"], "wait_s": COLORS["wait"]}
    for key in ["sync_s", "data_s", "wait_s"]:
        ax.bar(x, parts[key], bottom=bottom, color=colors[key], label=labels[key], width=0.6)
        bottom += parts[key]

    for i, (t, row) in enumerate(parts.iterrows()):
        total = row.sum()
        ax.text(i, total + 0.08, f"{total:.2f} s\n(wait {row['wait_s'] / total:.0%})",
                ha="center", fontsize=8)
    ax.set_xticks(x, [f"{t:g}" for t in parts.index])
    ax.set_xlabel("Tone time T (s)")
    ax.set_ylabel("Latency (s), mean per message")
    ax.set_ylim(0, bottom.max() * 1.2)
    ax.set_title("Loopback cable: what the latency consists of")
    ax.grid(True, axis="y", alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "3_latency_breakdown.png", dpi=150)


def efficiency_table(df, key):
    g = df.groupby(key)
    table = pd.DataFrame({
        "goodput": g["goodput_bps"].mean() / g["gross_bps"].mean(),
        "effective": g["effective_bps"].mean() / g["gross_bps"].mean(),
    })
    table["errors"] = table["effective"] - table["goodput"]
    table["overhead"] = 1 - table["effective"]
    return table


def plot_efficiency(set1, set2, out, set1_order):
    t1 = efficiency_table(set1, "conditions").loc[set1_order[::-1]]
    t2 = efficiency_table(set2, "conditions")
    t2 = t2.loc[set2.groupby("conditions")["tone_time"].first().sort_values(ascending=False).index]

    fig, axes = plt.subplots(2, 1, figsize=(10, 0.45 * (len(t1) + len(t2)) + 3),
                             gridspec_kw={"height_ratios": [len(t1), len(t2)]})
    parts = [("goodput", "correct data (goodput)"), ("errors", "lost to errors"),
             ("overhead", "protocol overhead (start tone)")]
    for ax, table, title in [(axes[0], t1, f"Set 1: physical conditions, T = {SET1_TONE_TIME:g} s"),
                             (axes[1], t2, "Set 2: loopback cable, protocol parameters")]:
        y = np.arange(len(table))
        left = np.zeros(len(table))
        for key, label in parts:
            ax.barh(y, table[key] * 100, left=left, color=COLORS[key], label=label)
            left += table[key] * 100
        for i, value in enumerate(table["goodput"]):
            ax.text(min(value * 100, 88) + 1, i, f"{value:.0%}", va="center", fontsize=8,
                    color="white" if value > 0.15 else "black", fontweight="bold")
        ax.set_yticks(y, [wrap(c) for c in table.index], fontsize=8)
        ax.set_xlim(0, 100)
        ax.set_title(title, fontsize=10)
        ax.grid(True, axis="x", alpha=0.3)
    axes[1].set_xlabel("Share of the theoretical bit rate (%)")
    fig.suptitle("Protocol efficiency: how much of the theoretical bit rate arrives as correct data",
                 fontsize=11)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.955), ncol=3, fontsize=8)
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    fig.savefig(out / "4_efficiency.png", dpi=150)


def outcome_shares(df):
    """Share of all sent characters: received correctly, or lost to each error type."""
    total = df["n_chars"].sum()
    synced = df[df["synced"] == 1]
    lost = {"sub": synced["char_substitutions"].sum() / total,
            "del": synced["char_deletions"].sum() / total,
            "ins": synced["char_insertions"].sum() / total,
            "nosync": df.loc[df["synced"] == 0, "n_chars"].sum() / total}
    correct = max(0.0, 1 - lost["sub"] - lost["del"] - lost["nosync"])
    return {"correct": correct, **lost}


def plot_human(set1, set2, human, out):
    """The person at the piano compared with the best machine runs over the air and the cable."""
    groups = []
    if not set2.empty:
        best = set2.groupby("conditions")["goodput_bps"].mean().idxmax()
        t = set2.loc[set2["conditions"] == best, "tone_time"].iloc[0]
        groups.append((f"Machine, loopback cable\n(best: T = {t:g} s)", set2[set2["conditions"] == best]))
    if not set1.empty:
        best = set1.groupby("conditions")["goodput_bps"].mean().idxmax()
        groups.append((f"Machine, over the air\n(best: {best})", set1[set1["conditions"] == best]))
    for conditions, df in human.groupby("conditions"):
        groups.append((f"Human: {conditions}", df))

    fig, (ax_rate, ax_out) = plt.subplots(1, 2, figsize=(13, 0.9 * len(groups) + 3),
                                          gridspec_kw={"width_ratios": [1, 1.2]})
    y = np.arange(len(groups))[::-1]  # first group on top
    height = 0.38
    for i, (label, df) in zip(y, groups):
        effective, goodput = df["effective_bps"].mean(), df["goodput_bps"].mean()
        ax_rate.barh(i + height / 2, effective, height, color=COLORS["data"],
                     label="effective bit rate" if i == y[0] else None)
        ax_rate.barh(i - height / 2, goodput, height, color=COLORS["goodput"],
                     label="goodput" if i == y[0] else None)
        notes_per_s = effective / BITS_PER_SYMBOL
        rate = f"{notes_per_s:.2f}" if notes_per_s < 10 else f"{notes_per_s:.0f}"
        ax_rate.text(effective * 1.15, i + height / 2, f"{effective:.1f} bit/s ({rate} notes/s)",
                     va="center", fontsize=8)
        ax_rate.text(max(goodput, 0.1) * 1.15, i - height / 2, f"{goodput:.1f} bit/s", va="center", fontsize=8)
    ax_rate.set_xscale("log")
    ax_rate.xaxis.set_major_formatter(ScalarFormatter())
    ax_rate.set_xlim(right=ax_rate.get_xlim()[1] * 8)  # room for the labels
    ax_rate.set_yticks(y, [wrap(label, 30) for label, _ in groups], fontsize=8)
    ax_rate.set_xlabel("bit/s (log scale)")
    ax_rate.set_title("Speed", fontsize=10)
    ax_rate.grid(True, axis="x", which="both", alpha=0.3)
    ax_rate.legend(fontsize=8, loc="lower right")

    parts = [("correct", "received correctly", COLORS["goodput"]),
             ("sub", "wrong note", COLORS["sub"]),
             ("del", "missed note", COLORS["del"]),
             ("ins", "extra note", COLORS["ins"]),
             ("nosync", "start tone not heard", COLORS["nosync"])]
    for i, (_, df) in zip(y, groups):
        shares = outcome_shares(df)
        left = 0.0
        for key, label, color in parts:
            ax_out.barh(i, shares[key] * 100, left=left, color=color, height=0.6,
                        label=label if i == y[0] else None)
            left += shares[key] * 100
        cents = df["mean_abs_cents"].mean()
        ax_out.text(101, i, f"{shares['correct']:.0%} correct\n|pitch error| {cents:.1f} cents",
                    va="center", fontsize=8)
    ax_out.set_yticks(y, [""] * len(groups))
    ax_out.set_xlim(0, 135)
    ax_out.set_xlabel("Characters (% of all sent)")
    ax_out.set_title("What arrived", fontsize=10)
    ax_out.grid(True, axis="x", alpha=0.3)
    ax_out.legend(fontsize=8, loc="upper center", bbox_to_anchor=(0.45, -0.18), ncol=3)

    fig.suptitle("A person at the piano vs. the machine", fontsize=11)
    fig.tight_layout()
    fig.savefig(out / "5_human_vs_machine.png", dpi=150)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv", nargs="?", default="results/runs.csv")
    parser.add_argument("--out", default="plots")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    set1, set2, human, skipped = load(args.csv)
    print(f"Set 1: {set1['conditions'].nunique()} conditions, {len(set1)} runs")
    print(f"Set 2: {set2['conditions'].nunique()} conditions, {len(set2)} runs")
    if skipped:
        print("Not in either set:", ", ".join(skipped))

    table = plot_losses(set1, out)
    plot_goodput(set2, out)
    plot_latency(set2, out)
    plot_efficiency(set1, set2, out, list(table["conditions"]))
    if not human.empty:
        print(f"Human: {human['conditions'].nunique()} conditions, {len(human)} runs")
        plot_human(set1, set2, human, out)
    print(f"Plots saved to {out.resolve()}")


if __name__ == "__main__":
    main()