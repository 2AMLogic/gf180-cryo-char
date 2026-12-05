"""Plot the congestion markers from the three matched core-only OpenROAD trials."""

import argparse
import csv
from pathlib import Path
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize
from matplotlib.patches import Rectangle
import numpy as np


def render(runs, placement, output):
    with placement.open() as stream:
        sizes = {r["id"]: (int(r["width_nm"]), int(r["height_nm"])) for r in csv.DictReader(stream)}
    cases = ("carrier", "packed", "spread")
    names = ("Carrier", "Compact", "Spread")
    fig, axes = plt.subplots(1, 3, figsize=(10.3, 4.1), sharey=True, layout="constrained")
    fig.suptitle("Track demand on the 45-macro CryoChar core", fontsize=15, weight="bold")
    bins = np.arange(0, 3.025, 0.084)
    norm = Normalize(0, 20, clip=True)
    cmap = plt.get_cmap("inferno_r").copy()
    cmap.set_bad((1, 1, 1, 0))
    for ax, case, title in zip(axes, cases, names):
        directory = runs / case
        source = (directory / "input.def").read_text()
        width, height = [int(v) / 2e6 for v in re.search(
            r"DIEAREA \( 0 0 \) \( (\d+) (\d+) \)", source).groups()]
        heat = np.zeros((len(bins) - 1, len(bins) - 1))
        markers = re.findall(r"congestion:(\d+)\s+bbox = \(([\d.]+), ([\d.]+)\) - \(([\d.]+), ([\d.]+)\)",
                             (directory / "congestion.rpt").read_text())
        for value, x0, y0, x1, y1 in markers:
            col = int((float(x0) + float(x1)) / 168)
            row = int((float(y0) + float(y1)) / 168)
            heat[row, col] = max(heat[row, col], int(value))
        for master, x, y in re.findall(r"^- \S+ (\S+) \+ FIXED \( (\d+) (\d+) \) N ;$", source, re.M):
            wid, hei = sizes[master.removesuffix("_kelvin")]
            ax.add_patch(Rectangle((int(x) / 2e6, int(y) / 2e6), wid / 1e6, hei / 1e6,
                                   facecolor="#edf0f3", edgecolor="#687480", linewidth=0.45))
        image = ax.pcolormesh(bins, bins, np.ma.masked_equal(heat, 0), cmap=cmap, norm=norm, alpha=0.84)
        outline = Rectangle((0, 0), width, height, fill=False, edgecolor="#13212c", linewidth=0.9)
        ax.add_patch(outline)
        image.set_clip_path(outline)
        fraction = 1 - sum(w * h for w, h in sizes.values()) / (width * height * 1e12)
        ax.set_title(f"{title} · {fraction:.2%} open", fontsize=11)
        ax.set_aspect("equal")
        ax.set_xlim(0, 2.95)
        ax.set_ylim(0, 2.85)
        ax.set_xticks([0, 1, 2])
        ax.set_yticks([0, 1, 2])
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_xlabel("mm")
    axes[0].set_ylabel("mm")
    bar = fig.colorbar(image, ax=axes, location="bottom", shrink=0.6, aspect=50, pad=0.07)
    bar.set_ticks([0, 5, 10, 15, 20], labels=["0", "5", "10", "15", "20+"])
    bar.set_label("Largest reported excess track demand in each 84 µm square", fontsize=9)
    fig.savefig(output, dpi=180, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path)
    parser.add_argument("placement", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    render(args.runs, args.placement, args.output)
