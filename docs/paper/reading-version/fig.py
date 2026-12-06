# Figure 1 for "Counting the Cost". SPDX-License-Identifier: Apache-2.0
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

fig, ax = plt.subplots(figsize=(9, 7.4), dpi=200)
ax.set_xlim(0, 100); ax.set_ylim(0, 86); ax.axis("off")
INK = "#1f2933"; LINE = "#52606d"
FILL_A = "#e6f0fa"; FILL_B = "#fdf1dc"; FILL_C = "#e8f3ea"; FILL_D = "#f1f3f5"

def box(x, y, w, h, title, lines, fill, tsize=10.5):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3,rounding_size=1.2",
                                fc=fill, ec=LINE, lw=1.1))
    top = y + h - 2.6
    if title:
        ax.text(x + w/2, top, title, ha="center", va="center", fontsize=tsize, fontweight="bold", color=INK)
        top -= 3.8
    for i, t in enumerate(lines):
        ax.text(x + w/2, top - i*3.2, t, ha="center", va="center", fontsize=8.6, color=INK)

def arrow(x1, y1, x2, y2, label=None, lx=0, ly=0, ha="center"):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle="-|>", color=LINE, lw=1.2, shrinkA=2, shrinkB=2))
    if label:
        ax.text((x1+x2)/2 + lx, (y1+y2)/2 + ly, label, ha=ha, va="center", fontsize=8, color=LINE)

# Application side
box(2, 69, 25, 15, "Application threads", ["interpreted code;", "compiled array stores", "in restricted fixtures"], FILL_A)
box(32, 69, 28, 15, "Prewrite check", ["coalesced per slot and epoch;", "first store records the old", "target and the slot"], FILL_A)
box(70, 69, 28, 15, "Weak reads", ["Reference.get and", "JNI weak globals"], FILL_A)
arrow(27.5, 76.5, 31.5, 76.5)

# Collector side, inside the policy frame
ax.add_patch(Rectangle((1, 31.5), 98, 25.5, fill=False, ec=LINE, lw=1.0, ls=(0, (4, 3))))
ax.text(50, 54.4, "Collection policy selects one pause kind at a time: RC, Initial, Final or Full",
        ha="center", va="center", fontsize=8.4, color=LINE, style="italic")
box(4, 33.5, 29, 18, "RC pause (app stopped)", ["scan roots and boot image;", "apply increments, then", "deferred decrements; free", "objects at count zero"], FILL_C, 10)
box(36, 33.5, 29, 18, "Tracing cycle", ["Initial pause, concurrent", "marking, Final pause;", "process references,", "reclaim cycles"], FILL_C, 10)
box(68, 33.5, 28, 18, "Full collection", ["stop-the-world fallback", "with reference", "processing"], FILL_D, 10)

arrow(40, 68.5, 20, 57.4, "old targets and\nlogged slots", -9.5, 0.6)
arrow(48, 68.5, 49, 57.4, "old targets\nwhile marking", 9, 0.6)
arrow(82, 68.5, 60, 57.4, "protect target\nwhile marking", 11.5, 0.6)

# Native side
box(2, 17.5, 96, 7, "", ["Native snapshot refresh: dirty owners at RC pauses; all tracked owners at Initial, Final and Full"], FILL_B)
ax.texts[-1].set_fontsize(9); ax.texts[-1].set_fontweight("bold"); ax.texts[-1].set_y(21)
arrow(18.5, 25, 18.5, 33, "net count updates", 12.5, 0)
arrow(50.5, 25, 50.5, 33, "strong native edges", 13.5, 0)
arrow(82, 25, 82, 33)
box(24, 1, 52, 10.5, "Native-capable owners", ["Class, DexCache, ClassLoader, Reference"], FILL_B)
arrow(50, 12, 50, 17, "changed owners", 11.5, 0)

fig.savefig(sys.argv[1], bbox_inches="tight", facecolor="white")
