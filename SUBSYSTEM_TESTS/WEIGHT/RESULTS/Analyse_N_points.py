import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from sklearn.metrics import r2_score, mean_squared_error
import os
import sys
import glob

# ==================== CONFIGURATION ====================
OUTPUT_DIR = "calibration_results"
# =======================================================

os.makedirs(OUTPUT_DIR, exist_ok=True)

print("="*70)
print("  N-POINT CALIBRATION ANALYSIS")
print("  Supports 3, 5, 6, 7+ calibration points")
print("="*70)

# ==================== LOAD DATA ====================
if len(sys.argv) > 1:
    DATA_FILE = sys.argv[1]
else:
    # Look for calibration files
    calib_files = glob.glob("CalibrationData_*Point_*.csv")
    if calib_files:
        print("\nAvailable calibration files:")
        for i, f in enumerate(sorted(calib_files), 1):
            print(f"  {i}. {f}")
        
        choice = int(input("\nSelect file (or 0 to enter path manually): "))
        if choice == 0:
            DATA_FILE = input("Enter file path: ")
        else:
            DATA_FILE = sorted(calib_files)[choice - 1]
    else:
        DATA_FILE = input("Enter calibration data file path: ")

print(f"\n✓ Loading: {DATA_FILE}")
df = pd.read_csv(DATA_FILE, delimiter=';')

# Get calibration points
weights = sorted(df['weight'].unique())
num_points = len(weights)

print(f"✓ Found {num_points} calibration points: {weights}")
print(f"✓ Total samples: {len(df)}")

# Calculate mean ADC for each weight
means = df.groupby('weight')['Raw_ADC'].agg(['mean', 'std', 'count']).reset_index()
means.columns = ['weight', 'mean_adc', 'std_adc', 'count']

print("\nCalibration point statistics:")
for _, row in means.iterrows():
    print(f"  {row['weight']:>6.0f}g: ADC={row['mean_adc']:.1f} ± {row['std_adc']:.1f} ({int(row['count'])} samples)")

# ============================================================================
# LINEAR CALIBRATION
# ============================================================================

print("\n" + "="*70)
print(f"  LINEAR CALIBRATION ({num_points} points)")
print("="*70)

# Fit linear: weight = slope * (ADC - offset)
X = means['mean_adc'].values.reshape(-1, 1)
y = means['weight'].values

# Calculate slope and offset
from sklearn.linear_model import LinearRegression
model_linear = LinearRegression()
model_linear.fit(X, y)

slope_linear = model_linear.coef_[0]
intercept_linear = model_linear.intercept_
offset_linear = -intercept_linear / slope_linear

y_pred_linear = model_linear.predict(X)
errors_linear = y - y_pred_linear
r2_linear = r2_score(y, y_pred_linear)
rmse_linear = np.sqrt(mean_squared_error(y, y_pred_linear))

print(f"\nEquation: weight = {slope_linear:.8f} × (ADC - {offset_linear:.2f})")
print(f"R² Score: {r2_linear:.10f}")
print(f"RMSE: {rmse_linear:.2f}g")

print(f"\nResidual errors at calibration points:")
for weight, error in zip(means['weight'], errors_linear):
    status = "✓" if abs(error) < 10 else "⚠" if abs(error) < 50 else "✗"
    print(f"  {status} {weight:>6.0f}g: {error:+7.2f}g")

# Test on all samples
all_pred_linear = slope_linear * (df['Raw_ADC'] - offset_linear)
all_errors_linear = all_pred_linear - df['weight']

print(f"\nValidation on all {len(df)} samples:")
print(f"  Max Error:  {np.abs(all_errors_linear).max():.2f}g")
print(f"  Mean Error: {np.abs(all_errors_linear).mean():.2f}g")
print(f"  Std Dev:    {all_errors_linear.std():.2f}g")

# ============================================================================
# POLYNOMIAL CALIBRATION (2nd order)
# ============================================================================

print("\n" + "="*70)
print(f"  POLYNOMIAL CALIBRATION (2nd order, {num_points} points)")
print("="*70)

# Fit polynomial: weight = a0 + a1*ADC + a2*ADC²
poly_coeffs = np.polyfit(means['mean_adc'], means['weight'], deg=2)
a2, a1, a0 = poly_coeffs

print(f"\nPolynomial Equation:")
print(f"  weight = {a0:.6f}")
print(f"         + {a1:.8f} × ADC")
print(f"         + {a2:.12e} × ADC²")

# Predict at calibration points
y_pred_poly = a0 + a1 * means['mean_adc'] + a2 * means['mean_adc']**2
errors_poly = y - y_pred_poly
r2_poly = r2_score(y, y_pred_poly)
rmse_poly = np.sqrt(mean_squared_error(y, y_pred_poly))

print(f"\nR² Score: {r2_poly:.10f}")
print(f"RMSE: {rmse_poly:.2f}g")

print(f"\nResidual errors at calibration points:")
for weight, error in zip(means['weight'], errors_poly):
    status = "✓" if abs(error) < 10 else "⚠" if abs(error) < 50 else "✗"
    print(f"  {status} {weight:>6.0f}g: {error:+7.2f}g")

# Test on all samples
all_pred_poly = a0 + a1 * df['Raw_ADC'] + a2 * df['Raw_ADC']**2
all_errors_poly = all_pred_poly - df['weight']

print(f"\nValidation on all {len(df)} samples:")
print(f"  Max Error:  {np.abs(all_errors_poly).max():.2f}g")
print(f"  Mean Error: {np.abs(all_errors_poly).mean():.2f}g")
print(f"  Std Dev:    {all_errors_poly.std():.2f}g")

# ============================================================================
# COMPARISON
# ============================================================================

print("\n" + "="*70)
print("  COMPARISON: LINEAR vs POLYNOMIAL")
print("="*70)

improvement = np.abs(all_errors_linear).mean() - np.abs(all_errors_poly).mean()

print(f"\n{'Metric':<35} {'Linear':<20} {'Polynomial':<20}")
print("-"*75)
print(f"{'R² Score':<35} {r2_linear:<20.10f} {r2_poly:<20.10f}")
print(f"{'RMSE (calibration points)':<35} {rmse_linear:<20.2f}g {rmse_poly:<20.2f}g")
print(f"{'Max Error (all samples)':<35} {np.abs(all_errors_linear).max():<20.2f}g {np.abs(all_errors_poly).max():<20.2f}g")
print(f"{'Mean Abs Error':<35} {np.abs(all_errors_linear).mean():<20.2f}g {np.abs(all_errors_poly).mean():<20.2f}g")
print(f"{'Std Deviation':<35} {all_errors_linear.std():<20.2f}g {all_errors_poly.std():<20.2f}g")

print(f"\nImprovement (Linear → Polynomial): {improvement:.2f}g")

# Check polynomial coefficient magnitude
print(f"\nPolynomial coefficient a₂ = {a2:.3e}")
if abs(a2) > 1e-9:
    print("  → Significant non-linearity detected!")
    print("  → Polynomial calibration strongly recommended")
elif abs(a2) > 1e-11:
    print("  → Moderate non-linearity detected")
    print("  → Polynomial calibration beneficial")
else:
    print("  → Load cell is highly linear")
    print("  → Linear calibration sufficient")

# ============================================================================
# RECOMMENDATION
# ============================================================================

print("\n" + "="*70)
print("  RECOMMENDATION")
print("="*70)

if num_points < 5:
    print("\n⚠ WARNING: Limited calibration points")
    print(f"  You have {num_points} points. For polynomial calibration:")
    print("  • Minimum: 3 points (mathematically possible, prone to overfitting)")
    print("  • Recommended: 5-7 points (robust least-squares fitting)")
    print("  • Professional: 7-10 points (high confidence)")

if improvement > 5.0 and abs(a2) > 1e-11:
    print("\n✓ STRONG RECOMMENDATION: Use POLYNOMIAL calibration")
    print(f"  • Improvement: {improvement:.1f}g")
    print(f"  • Non-linearity coefficient: {a2:.3e}")
    print(f"  • Your load cell shows significant non-linearity")
    recommended = "polynomial"
elif improvement > 1.0:
    print("\n✓ RECOMMENDATION: Use POLYNOMIAL calibration")
    print(f"  • Improvement: {improvement:.1f}g")
    print(f"  • Better accuracy across full range")
    recommended = "polynomial"
elif abs(a2) < 1e-12:
    print("\n✓ RECOMMENDATION: Use LINEAR calibration")
    print(f"  • Load cell is highly linear")
    print(f"  • Polynomial provides minimal benefit")
    recommended = "linear"
else:
    print("\n✓ RECOMMENDATION: Use POLYNOMIAL calibration")
    print(f"  • Slight improvement for robustness")
    recommended = "polynomial"

# ============================================================================
# VISUALIZATIONS
# ============================================================================

fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(16, 12))

# Plot 1: Calibration curves
adc_range = np.linspace(df['Raw_ADC'].min(), df['Raw_ADC'].max(), 200)
weight_linear = slope_linear * (adc_range - offset_linear)
weight_poly = a0 + a1 * adc_range + a2 * adc_range**2

for weight in weights:
    subset = df[df['weight'] == weight]
    ax1.scatter(subset['Raw_ADC'], subset['weight'], alpha=0.3, s=15, label=f'{int(weight)}g samples')

ax1.plot(adc_range, weight_linear, 'b-', linewidth=2.5, label='Linear', alpha=0.7)
ax1.plot(adc_range, weight_poly, 'r-', linewidth=3, label='Polynomial', alpha=0.9)
ax1.scatter(means['mean_adc'], means['weight'], s=200, c='black', marker='X', 
           edgecolors='yellow', linewidths=2, label='Calib Points', zorder=10)

ax1.set_xlabel('Raw ADC Reading', fontsize=11, fontweight='bold')
ax1.set_ylabel('Weight (g)', fontsize=11, fontweight='bold')
ax1.set_title(f'{num_points}-Point Calibration Curves', fontsize=12, fontweight='bold')
ax1.legend(loc='best', fontsize=8)
ax1.grid(True, alpha=0.3)

# Plot 2: Error at each calibration point
x_pos = np.arange(len(weights))
width = 0.35

ax2.bar(x_pos - width/2, errors_linear, width, label='Linear', 
        color='steelblue', alpha=0.7, edgecolor='black')
ax2.bar(x_pos + width/2, errors_poly, width, label='Polynomial', 
        color='red', alpha=0.7, edgecolor='black')

ax2.axhline(0, color='black', linewidth=1.5, linestyle='-')
ax2.axhline(50, color='orange', linewidth=1, linestyle=':', alpha=0.5)
ax2.axhline(-50, color='orange', linewidth=1, linestyle=':', alpha=0.5)
ax2.set_xlabel('Weight Point', fontsize=11, fontweight='bold')
ax2.set_ylabel('Residual Error (g)', fontsize=11, fontweight='bold')
ax2.set_title('Error at Calibration Points', fontsize=12, fontweight='bold')
ax2.set_xticks(x_pos)
ax2.set_xticklabels([f"{int(w)}g" for w in weights], rotation=45)
ax2.legend()
ax2.grid(True, alpha=0.3, axis='y')

# Plot 3: Error distribution
ax3.hist(all_errors_linear, bins=50, color='steelblue', alpha=0.6, 
         label=f'Linear (μ={np.abs(all_errors_linear).mean():.1f}g)', edgecolor='black')
ax3.hist(all_errors_poly, bins=50, color='red', alpha=0.6, 
         label=f'Poly (μ={np.abs(all_errors_poly).mean():.1f}g)', edgecolor='black')
ax3.axvline(0, color='black', linewidth=2, linestyle='--')
ax3.set_xlabel('Error (g)', fontsize=11, fontweight='bold')
ax3.set_ylabel('Frequency', fontsize=11, fontweight='bold')
ax3.set_title('Error Distribution (All Samples)', fontsize=12, fontweight='bold')
ax3.legend()
ax3.grid(True, alpha=0.3, axis='y')

# Plot 4: Summary
ax4.axis('off')
summary_text = f"""
{num_points}-POINT CALIBRATION ANALYSIS

CALIBRATION POINTS:
  {', '.join([f'{int(w)}g' for w in weights])}

LINEAR CALIBRATION:
  R² = {r2_linear:.6f}
  RMSE = {rmse_linear:.2f}g
  Mean Error = {np.abs(all_errors_linear).mean():.2f}g
  Max Error = {np.abs(all_errors_linear).max():.2f}g

POLYNOMIAL CALIBRATION:
  R² = {r2_poly:.6f}
  RMSE = {rmse_poly:.2f}g
  Mean Error = {np.abs(all_errors_poly).mean():.2f}g
  Max Error = {np.abs(all_errors_poly).max():.2f}g

POLYNOMIAL COEFFICIENTS:
  a₀ = {a0:.6f}
  a₁ = {a1:.8f}
  a₂ = {a2:.3e}

IMPROVEMENT: {improvement:.2f}g

RECOMMENDED: {recommended.upper()}
"""

ax4.text(0.1, 0.5, summary_text, fontsize=9, family='monospace',
         verticalalignment='center', bbox=dict(boxstyle='round', 
         facecolor='lightblue', alpha=0.3))

plt.suptitle(f'{num_points}-Point Calibration Analysis', fontsize=16, fontweight='bold')
plt.tight_layout()
plt.savefig(os.path.join(OUTPUT_DIR, f'calibration_analysis_{num_points}pt.png'), 
            dpi=300, bbox_inches='tight')
print(f"\n✓ Plots saved: {OUTPUT_DIR}/calibration_analysis_{num_points}pt.png")

# ============================================================================
# GENERATE FIRMWARE CODE
# ============================================================================

print("\n" + "="*70)
print("  STM32 FIRMWARE CODE")
print("="*70)

firmware_code = f"""
// ==========================================================================
//  LOAD CELL CALIBRATION PARAMETERS
//  Generated: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')}
//  Calibration: {num_points} points
// ==========================================================================

// LINEAR CALIBRATION
const double LINEAR_SLOPE  = {slope_linear:.8f};
const double LINEAR_OFFSET = {offset_linear:.2f};

// POLYNOMIAL CALIBRATION (RECOMMENDED: {recommended.upper()})
const double POLY_A0 = {a0:.6f};
const double POLY_A1 = {a1:.8f};
const double POLY_A2 = {a2:.12e};

// Performance metrics:
// - Linear RMSE:     {rmse_linear:.2f}g
// - Polynomial RMSE: {rmse_poly:.2f}g
// - Improvement:     {improvement:.2f}g

// ==================== CALIBRATION FUNCTIONS ====================

float adc_to_weight_linear(long raw_adc) {{
    return LINEAR_SLOPE * (raw_adc - LINEAR_OFFSET);
}}

float adc_to_weight_polynomial(long raw_adc) {{
    double adc = (double)raw_adc;
    return POLY_A0 + POLY_A1 * adc + POLY_A2 * adc * adc;
}}
"""

print(firmware_code)

with open(os.path.join(OUTPUT_DIR, f'calibration_params_{num_points}pt.h'), 'w') as f:
    f.write("#pragma once\n")
    f.write(firmware_code)

print(f"\n✓ Code saved: {OUTPUT_DIR}/calibration_params_{num_points}pt.h")

print("\n" + "="*70)
print("  🎉 ANALYSIS COMPLETE!")
print("="*70)
print(f"\nFiles generated:")
print(f"  • {OUTPUT_DIR}/calibration_analysis_{num_points}pt.png")
print(f"  • {OUTPUT_DIR}/calibration_params_{num_points}pt.h")
print(f"\nCalibration quality: {'Excellent' if num_points >= 6 else 'Good' if num_points >= 5 else 'Adequate' if num_points >= 3 else 'Insufficient'}")
print(f"Recommended method: {recommended.upper()}")
print("="*70)

plt.show()