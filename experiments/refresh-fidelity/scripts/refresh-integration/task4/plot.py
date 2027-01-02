"""Render reproduction-ready figures from processed Task 4 results."""

import argparse
import json
from pathlib import Path
from statistics import median

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt


def save_svg(fig, path):
    fig.savefig(path, metadata={"Date": None})
    content = path.read_text(encoding="utf-8")
    path.write_text("\n".join(line.rstrip() for line in content.splitlines()) + "\n",
                    encoding="utf-8", newline="\n")


def main(source, output):
    evidence = json.loads(source.read_text(encoding="utf-8-sig"))
    projects = set(evidence["performance_projects"])
    runs = [run for run in evidence["runs"] if run["project"] in projects]
    cells = sorted({run["cell"] for run in runs})
    phases = sorted({phase for run in runs for phase in run["workload"]}, key=lambda phase: int(phase.split("-")[1]))
    if not cells or not phases:
        raise ValueError("No complete repeated workload runs to plot")
    plt.rcParams.update({"font.size": 10, "svg.hashsalt": "stanner-task4", "axes.spines.top": False,
                         "axes.spines.right": False})
    fig, panels = plt.subplots(1, len(phases), figsize=(4.3 * len(phases), 3.2), sharey=True, squeeze=False)
    colors = {"A": "#4c6584", "B": "#087f8c", "C": "#9c681e", "D": "#853a64"}
    for ax, phase in zip(panels[0], phases):
        ax.set_title(f"{phase.removeprefix('rate-')} offered requests/s")
        for column, cell in enumerate(cells, start=1):
            values = [run["workload"][phase]["latency_all_ms"]["median"] for run in runs
                      if run["cell"] == cell and phase in run["workload"]]
            if values:
                ax.scatter([column] * len(values), values, color=colors[cell], s=34, alpha=.68)
        ax.set_xticks(range(1, len(cells) + 1), cells)
        ax.grid(axis="y", alpha=.25)
        ax.set_xlabel("STANNER condition")
    panels[0][0].set_ylabel("Per-run median HTTP latency (ms)")
    fig.tight_layout()
    save_svg(fig, output / "latency.svg")
    plt.close(fig)

    fig, panels = plt.subplots(1, len(phases), figsize=(4.3 * len(phases), 3.2), sharey=False, squeeze=False)
    for ax, phase in zip(panels[0], phases):
        offered = int(phase.split("-")[1])
        ax.axhline(offered, color="#67717a", linestyle="--", linewidth=1)
        ax.set_title(f"{offered} offered requests/s")
        for column, cell in enumerate(cells, start=1):
            values = [run["workload"][phase]["correct_rps"] for run in runs
                      if run["cell"] == cell and phase in run["workload"]]
            if values:
                ax.scatter([column] * len(values), values, color=colors[cell], s=34, alpha=.68)
        ax.set_xticks(range(1, len(cells) + 1), cells)
        ax.set_xlabel("STANNER condition")
        ax.grid(axis="y", alpha=.25)
    panels[0][0].set_ylabel("Correct requests/s")
    fig.tight_layout()
    save_svg(fig, output / "throughput.svg")
    plt.close(fig)

    scaling = {}
    for run in evidence["runs"]:
        if run.get("complete") and run["mode"] in ("paths", "queries") and run["scenario"] == "workload":
            key = (run["cell"], run["mode"], run["scale"], run["size"])
            scaling.setdefault(key, []).append(run)
    if scaling:
        fig, panels = plt.subplots(1, 2, figsize=(9, 3.5))
        titles = []
        columns = sorted(scaling)
        for column, key in enumerate(columns, start=1):
            cell, mode, scale, size = key
            titles.append(f"{cell} {mode}\n{3 + scale if mode == 'paths' else 7} targets, {size // 1024} KiB")
            group = scaling[key]
            for ax, metric in zip(panels, ("poll", "database")):
                values = ([run["edges"]["timing_ms"]["poll"]["median"] for run in group
                           if run["edges"]["timing_ms"].get("poll")] if metric == "poll" else
                          [run["storage"]["after"]["files"].get("refresh.sqlite", 0) / 1024 for run in group])
                if values:
                    ax.scatter([column] * len(values), values, color=colors[cell], s=34, alpha=.68)
                    ax.plot([column - .14, column + .14], [median(values)] * 2, color=colors[cell], linewidth=1.5)
        for ax, label in zip(panels, ("Completed poll median (ms)", "Refresh SQLite size (KiB)")):
            ax.set_xticks(range(1, len(titles) + 1), titles, rotation=25, ha="right")
            ax.set_ylabel(label)
            ax.grid(axis="y", alpha=.25)
        fig.tight_layout()
        save_svg(fig, output / "scaling.svg")
        plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    main(args.source, args.output)
