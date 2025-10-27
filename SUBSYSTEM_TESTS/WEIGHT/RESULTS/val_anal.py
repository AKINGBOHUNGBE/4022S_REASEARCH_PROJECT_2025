#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Analyze calibration validation results for 2-pt and 3-pt methods.

Input CSV must contain:
  timestamp, raw_adc, expected_weight_g, measured_2pt_g, error_2pt_g, measured_3pt_g, error_3pt_g

This script produces (in --outdir):
  - 2pt_measured_vs_expected.png
  - 2pt_residuals_bar.png
  - 3pt_measured_vs_expected.png
  - 3pt_residuals_bar.png
  - metrics_summary.txt
  - metrics_summary.csv
"""

import argparse
import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


def rmse(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x))))


def compute_metrics(exp: np.ndarray, meas: np.ndarray, err: np.ndarray) -> dict:
    return {
        "MAE (g)": float(np.mean(np.abs(err))),
        "RMSE (g)": rmse(err),
        "Max |error| (g)": float(np.max(np.abs(err))),
        "Mean error (bias, g)": float(np.mean(err)),
        "Std dev (g)": float(np.std(err, ddof=1)) if len(err) > 1 else 0.0,
        "Min expected (g)": float(np.min(exp)),
        "Max expected (g)": float(np.max(exp)),
        "N points": int(len(exp)),
    }


def plot_measured_vs_expected(exp, meas, title, outpath):
    """Measured vs Expected with a 45° reference line (no metrics box)."""
    plt.figure(figsize=(7.5, 6), dpi=150)
    ax = plt.gca()

    # 45° line
    lo = min(np.min(exp), np.min(meas))
    hi = max(np.max(exp), np.max(meas))
    ax.plot([lo, hi], [lo, hi], color="black", linewidth=1.2, linestyle="--", label="Ideal: y = x")

    # line + markers for measured vs expected
    ax.plot(exp, meas, marker="o", markersize=5, linewidth=1.8, color="#1f77b4", label="Measured")
    # light deviation guides
    for x, y in zip(exp, meas):
        ax.plot([x, x], [x, y], color="#bbbbbb", linewidth=0.8, alpha=0.8)

    ax.set_title(title)
    ax.set_xlabel("Expected weight (g)")
    ax.set_ylabel("Measured weight (g)")
    ax.grid(True, linewidth=0.5, alpha=0.4)
    ax.legend(frameon=True)

    plt.tight_layout()
    plt.savefig(outpath, bbox_inches="tight")
    plt.close()


def plot_residual_bars(exp, err, title, outpath):
    """Residuals as a bar chart centered on zero with labels (like your example)."""
    # Average by expected weight (if duplicates present)
    df = pd.DataFrame({"expected": exp, "error": err}).groupby("expected", as_index=False).mean()
    x_labels = df["expected"].astype(int).astype(str).values
    y = df["error"].values

    lim = max(10, float(np.max(np.abs(y)) * 1.2))

    plt.figure(figsize=(9, 4.8), dpi=150)
    ax = plt.gca()
    bars = ax.bar(x_labels, y, color="#2ca02c", edgecolor="black", linewidth=0.7, alpha=0.95)

    # zero line + light grid
    ax.axhline(0, color="black", linewidth=1.1)
    ax.grid(True, axis="y", linewidth=0.5, alpha=0.35)
    ax.set_ylim(-lim, lim)

    ax.set_title(title)
    ax.set_xlabel("Expected weight (g)")
    ax.set_ylabel("Error (Measured − Expected) (g)")

    # labels
    for rect, val in zip(bars, y):
        h = rect.get_height()
        offset = 3 if h >= 0 else -12
        ax.text(rect.get_x() + rect.get_width() / 2.0, h + offset, f"{val:.1f}g",
                ha="center", va="center", fontsize=9, color="black")

    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)

    plt.tight_layout()
    plt.savefig(outpath, bbox_inches="tight")
    plt.close()


def main():
    ap = argparse.ArgumentParser(description="Analyze 2-pt and 3-pt calibration validation data.")
    ap.add_argument("--in", dest="in_csv", required=True, help="Input CSV with validation columns.")
    ap.add_argument("--outdir", default=".", help="Directory for outputs.")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    df = pd.read_csv(args.in_csv)

    required = {
        "timestamp", "raw_adc", "expected_weight_g",
        "measured_2pt_g", "error_2pt_g",
        "measured_3pt_g", "error_3pt_g",
    }
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    # Sort by expected weight for nicer plots
    df = df.sort_values("expected_weight_g").reset_index(drop=True)

    # --- 2-Point ---
    exp2 = df["expected_weight_g"].to_numpy()
    meas2 = df["measured_2pt_g"].to_numpy()
    err2 = df["error_2pt_g"].to_numpy()
    metrics2 = compute_metrics(exp2, meas2, err2)

    plot_measured_vs_expected(
        exp2, meas2,
        "2-Point Calibration: Measured vs Expected",
        os.path.join(args.outdir, "2pt_measured_vs_expected.png"),
    )
    plot_residual_bars(
        exp2, err2,
        "2-Point Calibration: Residual Errors",
        os.path.join(args.outdir, "2pt_residuals_bar.png"),
    )

    # --- 3-Point ---
    exp3 = df["expected_weight_g"].to_numpy()
    meas3 = df["measured_3pt_g"].to_numpy()
    err3 = df["error_3pt_g"].to_numpy()
    metrics3 = compute_metrics(exp3, meas3, err3)

    plot_measured_vs_expected(
        exp3, meas3,
        "3-Point Calibration: Measured vs Expected",
        os.path.join(args.outdir, "3pt_measured_vs_expected.png"),
    )
    plot_residual_bars(
        exp3, err3,
        "3-Point Calibration: Residual Errors",
        os.path.join(args.outdir, "3pt_residuals_bar.png"),
    )

    # Write metrics to TXT and CSV (no on-plot boxes)
    txt_path = os.path.join(args.outdir, "metrics_summary.txt")
    with open(txt_path, "w") as f:
        f.write("== 2-Point Metrics ==\n")
        for k, v in metrics2.items():
            f.write(f"{k}: {v:.3f}\n")
        f.write("\n== 3-Point Metrics ==\n")
        for k, v in metrics3.items():
            f.write(f"{k}: {v:.3f}\n")

    csv_path = os.path.join(args.outdir, "metrics_summary.csv")
    metrics_df = pd.DataFrame([
        {"Method": "2-Point", **metrics2},
        {"Method": "3-Point", **metrics3},
    ])
    metrics_df.to_csv(csv_path, index=False)

    print("Wrote figures and metrics to:", os.path.abspath(args.outdir))
    print(" - 2pt_measured_vs_expected.png")
    print(" - 2pt_residuals_bar.png")
    print(" - 3pt_measured_vs_expected.png")
    print(" - 3pt_residuals_bar.png")
    print(" - metrics_summary.txt")
    print(" - metrics_summary.csv")


if __name__ == "__main__":
    main()
