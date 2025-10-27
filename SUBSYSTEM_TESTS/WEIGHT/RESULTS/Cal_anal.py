#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Make separate calibration plots for 2-pt & 3-pt and residual bar charts (styled like example).

Input CSV must have:
  Raw_ADC, Weight_g

Outputs in --outdir:
  - calibration_curve_2pt.png
  - calibration_curve_3pt.png
  - residuals_2pt_bars.png
  - residuals_3pt_bars.png
  - calibration_full_with_predictions_and_residuals.csv
  - calibration_residuals_summary.csv
"""

import argparse
import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# -------- Your calibration constants --------
CAL_2PT_SLOPE  = 0.038989556132
CAL_2PT_OFFSET = -4885.637797

CAL_3PT_SLOPE  = 0.038989555632
CAL_3PT_OFFSET = -4884.721885
# --------------------------------------------


def load_data(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    need = {"Raw_ADC", "Weight_g"}
    miss = need - set(df.columns)
    if miss:
        raise ValueError(f"Missing required columns: {sorted(miss)}")
    return df


def compute(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    # predictions
    df["pred_2pt"] = CAL_2PT_SLOPE * df["Raw_ADC"] + CAL_2PT_OFFSET
    df["pred_3pt"] = CAL_3PT_SLOPE * df["Raw_ADC"] + CAL_3PT_OFFSET
    # residuals (Applied - Predicted)
    df["resid_2pt"] = df["Weight_g"] - df["pred_2pt"]
    df["resid_3pt"] = df["Weight_g"] - df["pred_3pt"]
    return df


def _scatter_by_level(df: pd.DataFrame):
    """Return colors for points by weight level."""
    levels = sorted(df["Weight_g"].unique())
    cmap = plt.cm.get_cmap("tab20", max(10, len(levels)))
    color_map = {w: cmap(i % cmap.N) for i, w in enumerate(levels)}
    return [color_map[w] for w in df["Weight_g"]], color_map, levels


def plot_calibration_single(df: pd.DataFrame, method: str, out_png: str):
    # choose columns
    if method == "2pt":
        slope, off = CAL_2PT_SLOPE, CAL_2PT_OFFSET
        line_label = "2-Point fit"
        line_color = "#1f77b4"
    else:
        slope, off = CAL_3PT_SLOPE, CAL_3PT_OFFSET
        line_label = "3-Point fit"
        line_color = "#ff7f0e"

    # line range
    x_min, x_max = df["Raw_ADC"].min(), df["Raw_ADC"].max()
    x_line = np.linspace(x_min, x_max, 400)
    y_line = slope * x_line + off

    colors, color_map, levels = _scatter_by_level(df)

    plt.figure(figsize=(9, 6), dpi=150)
    plt.scatter(df["Raw_ADC"], df["Weight_g"], s=20, c=colors, alpha=0.8, edgecolors="none", label="Data")
    plt.plot(x_line, y_line, color=line_color, linewidth=2.6, label=line_label)
    plt.title(f"Load Cell Calibration — Raw ADC vs. Applied Weight ({method.upper()})")
    plt.xlabel("Raw ADC counts")
    plt.ylabel("Applied Weight (g)")
    plt.grid(True, linewidth=0.5, alpha=0.4)

    # legend: method + a few weight examples
    handles, labels = plt.gca().get_legend_handles_labels()
    for w in levels[:min(6, len(levels))]:
        handles.append(plt.Line2D([0], [0], marker="o", linestyle="", color=color_map[w],
                                  markersize=6, label=f"{int(w)} g"))
        labels.append(f"{int(w)} g")
    plt.legend(handles=handles, frameon=True, ncol=2)

    plt.tight_layout()
    plt.savefig(out_png, bbox_inches="tight")
    plt.close()


def _bar_residual_style(ax):
    """Make the residual bar chart look like your example."""
    ax.axhline(0, color="black", linewidth=1.1)  # baseline at zero
    ax.grid(True, axis="y", linewidth=0.5, alpha=0.35)
    # light spines
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)


def plot_residual_bars(df: pd.DataFrame, method: str, out_png: str):
    # average residual per weight level (that’s what the example suggests)
    col = "resid_2pt" if method == "2pt" else "resid_3pt"
    avg = (
        df.groupby("Weight_g", as_index=False)[col]
          .mean()
          .sort_values("Weight_g")
    )
    x = avg["Weight_g"].astype(int).astype(str).values  # labels as strings
    y = avg[col].values

    # y-limits symmetric around zero with a little headroom
    lim = max(10, np.nanmax(np.abs(y)) * 1.2)

    plt.figure(figsize=(10, 4.5), dpi=150)
    ax = plt.gca()
    bars = ax.bar(x, y, color="#2ca02c", edgecolor="black", linewidth=0.7, alpha=0.9)
    _bar_residual_style(ax)

    ax.set_ylim(-lim, lim)
    ax.set_xlabel("Applied Weight (g)")
    ax.set_ylabel("Error (g)")
    ax.set_title(f"Residuals by Weight — {method.upper()}")

    # value labels on/inside bars (like your example)
    for rect, val in zip(bars, y):
        h = rect.get_height()
        # Position label slightly above (positive) or below (negative) the bar end
        offset = 3 if h >= 0 else -12
        ax.text(rect.get_x() + rect.get_width()/2.0,
                h + offset,
                f"{val:+.2f}g".replace("+", ""),  # drop explicit '+'
                ha="center", va="center", fontsize=9, color="black")

    plt.tight_layout()
    plt.savefig(out_png, bbox_inches="tight")
    plt.close()


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    def rmse(s: pd.Series) -> float:
        return float(np.sqrt(np.mean(np.square(s))))
    summ = (
        df.groupby("Weight_g", as_index=False)
          .agg(n=("Raw_ADC", "size"),
               mean_resid_2pt=("resid_2pt", "mean"),
               std_resid_2pt=("resid_2pt", "std"),
               rmse_2pt=("resid_2pt", rmse),
               mean_resid_3pt=("resid_3pt", "mean"),
               std_resid_3pt=("resid_3pt", "std"),
               rmse_3pt=("resid_3pt", rmse))
          .sort_values("Weight_g")
    )
    overall = pd.DataFrame({
        "Weight_g": ["OVERALL"],
        "n": [len(df)],
        "mean_resid_2pt": [df["resid_2pt"].mean()],
        "std_resid_2pt": [df["resid_2pt"].std()],
        "rmse_2pt": [rmse(df["resid_2pt"])],
        "mean_resid_3pt": [df["resid_3pt"].mean()],
        "std_resid_3pt": [df["resid_3pt"].std()],
        "rmse_3pt": [rmse(df["resid_3pt"])],
    })
    return pd.concat([summ, overall], ignore_index=True)


def main():
    ap = argparse.ArgumentParser(description="Separate calibration plots (2pt & 3pt) and example-style residual bars.")
    ap.add_argument("--in", dest="in_csv", required=True, help="Path to input CSV (Raw_ADC,Weight_g)")
    ap.add_argument("--outdir", default=".", help="Directory to save outputs")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)

    df = load_data(args.in_csv)
    df = compute(df)

    # Save annotated dataset
    full_csv = os.path.join(args.outdir, "calibration_full_with_predictions_and_residuals.csv")
    df.to_csv(full_csv, index=False)

    # Separate calibration plots
    plot_calibration_single(df, "2pt", os.path.join(args.outdir, "calibration_curve_2pt.png"))
    plot_calibration_single(df, "3pt", os.path.join(args.outdir, "calibration_curve_3pt.png"))

    # Residual bar charts (styled like your example)
    plot_residual_bars(df, "2pt", os.path.join(args.outdir, "residuals_2pt_bars.png"))
    plot_residual_bars(df, "3pt", os.path.join(args.outdir, "residuals_3pt_bars.png"))

    # Per-level summary
    summary = summarize(df).round(3)
    summary_csv = os.path.join(args.outdir, "calibration_residuals_summary.csv")
    summary.to_csv(summary_csv, index=False)

    print("✓ Wrote:", full_csv)
    print("✓ Wrote:", summary_csv)
    print("✓ Wrote:", os.path.join(args.outdir, "calibration_curve_2pt.png"))
    print("✓ Wrote:", os.path.join(args.outdir, "calibration_curve_3pt.png"))
    print("✓ Wrote:", os.path.join(args.outdir, "residuals_2pt_bars.png"))
    print("✓ Wrote:", os.path.join(args.outdir, "residuals_3pt_bars.png"))


if __name__ == "__main__":
    main()
