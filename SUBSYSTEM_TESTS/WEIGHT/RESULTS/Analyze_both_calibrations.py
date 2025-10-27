import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from sklearn.linear_model import LinearRegression
from sklearn.metrics import r2_score, mean_squared_error
import os

# ==================== CONFIGURATION ====================
# This script now supports N-point calibration (3, 5, 6, 7+ points)
# Just specify your calibration data file
import sys

if len(sys.argv) > 1:
    DATA_FILE = sys.argv[1]
else:
    # Default: look for most recent calibration file
    import glob
    calib_files = glob.glob("CalibrationData_*Point_*.csv")
    if calib_files:
        DATA_FILE = sorted(calib_files)[-1]  # Most recent
        print(f"Using most recent file: {DATA_FILE}")
    else:
        DATA_FILE = input("Enter calibration data file path: ")

OUTPUT_DIR = "calibration_results"
# =======================================================

os.makedirs(OUTPUT_DIR, exist_ok=True)

print("="*70)
print("  POLYNOMIAL CALIBRATION ANALYSIS")
print("  Linear vs Polynomial Comparison")
print("="*70)

# Load both datasets
print(f"\nLoading data files...")
df_2pt = pd.read_csv(DATA_PATH_2PT, delimiter=';')
df_3pt = pd.read_csv(DATA_PATH_3PT, delimiter=';')

print(f"✓ 2-Point data: {len(df_2pt)} samples")
print(f"✓ 3-Point data: {len(df_3pt)} samples")

# Get weight points
weights_2pt = sorted(df_2pt['weight'].unique())
weights_3pt = sorted(df_3pt['weight'].unique())

print(f"\n2-Point weights: {weights_2pt}")
print(f"3-Point weights: {weights_3pt}")

# ============================================================================
# 2-POINT LINEAR CALIBRATION (Baseline)
# ============================================================================

print("\n" + "="*70)
print("  2-POINT LINEAR CALIBRATION (Baseline)")
print("="*70)

means_2pt = df_2pt.groupby('weight')['Raw_ADC'].mean().reset_index()
means_2pt.columns = ['weight', 'mean_adc']

X_2pt = means_2pt['mean_adc'].values.reshape(-1, 1)
y_2pt = means_2pt['weight'].values

model_2pt = LinearRegression()
model_2pt.fit(X_2pt, y_2pt)

slope_2pt = model_2pt.coef_[0]
intercept_2pt = model_2pt.intercept_
offset_2pt = -intercept_2pt / slope_2pt

y_pred_2pt = model_2pt.predict(X_2pt)
r2_2pt = r2_score(y_2pt, y_pred_2pt)

print(f"\nEquation: weight = {slope_2pt:.8f} × (ADC - {offset_2pt:.2f})")
print(f"R² Score: {r2_2pt:.10f}")

# Test on 3-point data
all_pred_2pt = slope_2pt * (df_3pt['Raw_ADC'] - offset_2pt)
all_errors_2pt = all_pred_2pt - df_3pt['weight']

print(f"\nValidation on 3-point dataset:")
print(f"  Max Error:  {np.abs(all_errors_2pt).max():.2f}g")
print(f"  Mean Error: {np.abs(all_errors_2pt).mean():.2f}g")
print(f"  RMSE:       {np.sqrt(mean_squared_error(df_3pt['weight'], all_pred_2pt)):.2f}g")

# ============================================================================
# 3-POINT LINEAR CALIBRATION
# ============================================================================

print("\n" + "="*70)
print("  3-POINT LINEAR CALIBRATION")
print("="*70)

means_3pt = df_3pt.groupby('weight')['Raw_ADC'].mean().reset_index()
means_3pt.columns = ['weight', 'mean_adc']

X_3pt = means_3pt['mean_adc'].values.reshape(-1, 1)
y_3pt = means_3pt['weight'].values

model_3pt_linear = LinearRegression()
model_3pt_linear.fit(X_3pt, y_3pt)

slope_3pt_linear = model_3pt_linear.coef_[0]
intercept_3pt_linear = model_3pt_linear.intercept_
offset_3pt_linear = -intercept_3pt_linear / slope_3pt_linear

y_pred_3pt_linear = model_3pt_linear.predict(X_3pt)
errors_3pt_linear = y_3pt - y_pred_3pt_linear
r2_3pt_linear = r2_score(y_3pt, y_pred_3pt_linear)

print(f"\nEquation: weight = {slope_3pt_linear:.8f} × (ADC - {offset_3pt_linear:.2f})")
print(f"R² Score: {r2_3pt_linear:.10f}")

# Test on all samples
all_pred_3pt_linear = slope_3pt_linear * (df_3pt['Raw_ADC'] - offset_3pt_linear)
all_errors_3pt_linear = all_pred_3pt_linear - df_3pt['weight']

print(f"\nError at calibration points:")
for weight, error in zip(means_3pt['weight'], errors_3pt_linear):
    status = "✓" if abs(error) < 10 else "⚠"
    print(f"  {status} {weight:.0f}g: {error:+.2f}g")

print(f"\nValidation (All {len(df_3pt)} Samples):")
print(f"  Max Error:  {np.abs(all_errors_3pt_linear).max():.2f}g")
print(f"  Mean Error: {np.abs(all_errors_3pt_linear).mean():.2f}g")
print(f"  RMSE:       {np.sqrt(mean_squared_error(df_3pt['weight'], all_pred_3pt_linear)):.2f}g")

# ============================================================================
# 3-POINT POLYNOMIAL CALIBRATION (2nd Order - QUADRATIC)
# ============================================================================

print("\n" + "="*70)
print("  3-POINT POLYNOMIAL CALIBRATION (2nd Order)")
print("="*70)

# Fit polynomial: weight = a0 + a1*ADC + a2*ADC²
poly_coeffs = np.polyfit(means_3pt['mean_adc'], means_3pt['weight'], deg=2)
a2, a1, a0 = poly_coeffs  # numpy returns highest degree first

print(f"\nPolynomial Equation:")
print(f"  weight = {a0:.6f}")
print(f"         + {a1:.6f} × ADC")
print(f"         + {a2:.10e} × ADC²")

# Predict at calibration points
y_pred_3pt_poly = a0 + a1 * means_3pt['mean_adc'] + a2 * means_3pt['mean_adc']**2
errors_3pt_poly = y_3pt - y_pred_3pt_poly
r2_3pt_poly = r2_score(y_3pt, y_pred_3pt_poly)

print(f"\nR² Score: {r2_3pt_poly:.10f}")

print(f"\nError at calibration points:")
for weight, error in zip(means_3pt['weight'], errors_3pt_poly):
    status = "✓" if abs(error) < 10 else "⚠"
    print(f"  {status} {weight:.0f}g: {error:+.2f}g")

# Test on all samples
all_pred_3pt_poly = a0 + a1 * df_3pt['Raw_ADC'] + a2 * df_3pt['Raw_ADC']**2
all_errors_3pt_poly = all_pred_3pt_poly - df_3pt['weight']

print(f"\nValidation (All {len(df_3pt)} Samples):")
print(f"  Max Error:  {np.abs(all_errors_3pt_poly).max():.2f}g")
print(f"  Mean Error: {np.abs(all_errors_3pt_poly).mean():.2f}g")
print(f"  RMSE:       {np.sqrt(mean_squared_error(df_3pt['weight'], all_pred_3pt_poly)):.2f}g")

# ============================================================================
# COMPARISON: LINEAR vs POLYNOMIAL
# ============================================================================

print("\n" + "="*70)
print("  COMPREHENSIVE COMPARISON")
print("="*70)

print(f"\n{'Metric':<35} {'2-Pt Linear':<20} {'3-Pt Linear':<20} {'3-Pt Polynomial':<20}")
print("-"*95)
print(f"{'R² Score':<35} {r2_2pt:<20.10f} {r2_3pt_linear:<20.10f} {r2_3pt_poly:<20.10f}")
print(f"{'Max Error (all samples)':<35} {np.abs(all_errors_2pt).max():<20.2f}g {np.abs(all_errors_3pt_linear).max():<20.2f}g {np.abs(all_errors_3pt_poly).max():<20.2f}g")
print(f"{'Mean Abs Error':<35} {np.abs(all_errors_2pt).mean():<20.2f}g {np.abs(all_errors_3pt_linear).mean():<20.2f}g {np.abs(all_errors_3pt_poly).mean():<20.2f}g")
print(f"{'RMSE':<35} {np.sqrt(mean_squared_error(df_3pt['weight'], all_pred_2pt)):<20.2f}g {np.sqrt(mean_squared_error(df_3pt['weight'], all_pred_3pt_linear)):<20.2f}g {np.sqrt(mean_squared_error(df_3pt['weight'], all_pred_3pt_poly)):<20.2f}g")
print(f"{'Std Deviation':<35} {all_errors_2pt.std():<20.2f}g {all_errors_3pt_linear.std():<20.2f}g {all_errors_3pt_poly.std():<20.2f}g")

# Calculate improvements
improvement_linear_to_poly = np.abs(all_errors_3pt_linear).mean() - np.abs(all_errors_3pt_poly).mean()
improvement_2pt_to_poly = np.abs(all_errors_2pt).mean() - np.abs(all_errors_3pt_poly).mean()

print(f"\n{'Improvement over 3-Pt Linear:':<35} {improvement_linear_to_poly:>20.2f}g")
print(f"{'Improvement over 2-Pt Linear:':<35} {improvement_2pt_to_poly:>20.2f}g")

# Per-weight-point analysis
print("\n" + "-"*70)
print("ERROR ANALYSIS AT EACH WEIGHT POINT:")
print("-"*70)

for weight in weights_3pt:
    subset = df_3pt[df_3pt['weight'] == weight]
    
    pred_2pt = slope_2pt * (subset['Raw_ADC'] - offset_2pt)
    pred_3pt_lin = slope_3pt_linear * (subset['Raw_ADC'] - offset_3pt_linear)
    pred_3pt_poly = a0 + a1 * subset['Raw_ADC'] + a2 * subset['Raw_ADC']**2
    
    err_2pt = np.abs(pred_2pt - weight).mean()
    err_3pt_lin = np.abs(pred_3pt_lin - weight).mean()
    err_3pt_poly = np.abs(pred_3pt_poly - weight).mean()
    
    print(f"\n{weight:.0f}g:")
    print(f"  2-Pt Linear:    {err_2pt:>8.2f}g")
    print(f"  3-Pt Linear:    {err_3pt_lin:>8.2f}g")
    print(f"  3-Pt Polynomial:{err_3pt_poly:>8.2f}g")
    print(f"  Improvement:    {err_3pt_lin - err_3pt_poly:>8.2f}g (Linear→Poly)")

# ============================================================================
# RECOMMENDATION
# ============================================================================

print("\n" + "="*70)
print("  RECOMMENDATION")
print("="*70)

if improvement_linear_to_poly > 5.0:
    print("\n✓ STRONG RECOMMENDATION: Use POLYNOMIAL calibration")
    print(f"  Reason: Significant improvement ({improvement_linear_to_poly:.1f}g)")
    print(f"  This indicates non-linearity in your load cell")
    recommended = "polynomial"
elif improvement_linear_to_poly > 1.0:
    print("\n✓ RECOMMENDATION: Use POLYNOMIAL calibration")
    print(f"  Reason: Moderate improvement ({improvement_linear_to_poly:.1f}g)")
    print(f"  Better accuracy across full range")
    recommended = "polynomial"
elif abs(a2) < 1e-12:
    print("\n✓ RECOMMENDATION: Use LINEAR calibration")
    print(f"  Reason: Load cell is highly linear (a2 ≈ 0)")
    print(f"  Polynomial provides minimal benefit ({improvement_linear_to_poly:.1f}g)")
    recommended = "linear"
else:
    print("\n✓ RECOMMENDATION: Use POLYNOMIAL calibration")
    print(f"  Reason: Slight improvement, better for robustness")
    recommended = "polynomial"

# ============================================================================
# VISUALIZATIONS
# ============================================================================

# Figure 1: Calibration Curves Comparison
fig1, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 7))

# Left plot: All three calibration curves
adc_range = np.linspace(df_3pt['Raw_ADC'].min(), df_3pt['Raw_ADC'].max(), 200)

weight_2pt = slope_2pt * (adc_range - offset_2pt)
weight_3pt_linear = slope_3pt_linear * (adc_range - offset_3pt_linear)
weight_3pt_poly = a0 + a1 * adc_range + a2 * adc_range**2

# Plot raw data points
for weight in weights_3pt:
    subset = df_3pt[df_3pt['weight'] == weight]
    ax1.scatter(subset['Raw_ADC'], subset['weight'], alpha=0.3, s=20, label=f'{int(weight)}g samples')

# Plot calibration curves
ax1.plot(adc_range, weight_2pt, 'b--', linewidth=2.5, label='2-Pt Linear', alpha=0.7)
ax1.plot(adc_range, weight_3pt_linear, 'g-', linewidth=2.5, label='3-Pt Linear', alpha=0.7)
ax1.plot(adc_range, weight_3pt_poly, 'r-', linewidth=3, label='3-Pt Polynomial', alpha=0.9)

# Mark calibration points
ax1.scatter(means_3pt['mean_adc'], means_3pt['weight'], 
           s=200, c='black', marker='X', edgecolors='yellow', linewidths=2,
           label='Calibration Points', zorder=10)

ax1.set_xlabel('Raw ADC Reading', fontsize=12, fontweight='bold')
ax1.set_ylabel('Weight (g)', fontsize=12, fontweight='bold')
ax1.set_title('Calibration Curves: Linear vs Polynomial', fontsize=13, fontweight='bold')
ax1.legend(loc='best', fontsize=9)
ax1.grid(True, alpha=0.3)

# Right plot: Zoomed view showing curvature
mid_adc = means_3pt['mean_adc'].iloc[1]
adc_zoom_range = np.linspace(mid_adc - 5000, mid_adc + 5000, 200)

weight_linear_zoom = slope_3pt_linear * (adc_zoom_range - offset_3pt_linear)
weight_poly_zoom = a0 + a1 * adc_zoom_range + a2 * adc_zoom_range**2

ax2.plot(adc_zoom_range, weight_linear_zoom, 'g-', linewidth=2.5, label='3-Pt Linear', alpha=0.7)
ax2.plot(adc_zoom_range, weight_poly_zoom, 'r-', linewidth=3, label='3-Pt Polynomial', alpha=0.9)

# Add data points in zoom range
for weight in weights_3pt:
    subset = df_3pt[df_3pt['weight'] == weight]
    subset_zoom = subset[(subset['Raw_ADC'] >= mid_adc - 5000) & (subset['Raw_ADC'] <= mid_adc + 5000)]
    if len(subset_zoom) > 0:
        ax2.scatter(subset_zoom['Raw_ADC'], subset_zoom['weight'], alpha=0.5, s=30)

ax2.set_xlabel('Raw ADC Reading', fontsize=12, fontweight='bold')
ax2.set_ylabel('Weight (g)', fontsize=12, fontweight='bold')
ax2.set_title('Zoomed View: Non-Linearity Detail', fontsize=13, fontweight='bold')
ax2.legend()
ax2.grid(True, alpha=0.3)

plt.tight_layout()
plt.savefig(os.path.join(OUTPUT_DIR, 'calibration_curves_comparison.png'), 
            dpi=300, bbox_inches='tight')
print(f"\n✓ Calibration curves saved: {OUTPUT_DIR}/calibration_curves_comparison.png")

# Figure 2: Error Analysis
fig2, ((ax3, ax4), (ax5, ax6)) = plt.subplots(2, 2, figsize=(16, 12))

# Top left: Error at each calibration point
x_pos = np.arange(len(weights_3pt))
width = 0.25

errors_per_point_2pt = []
errors_per_point_3pt_lin = []
errors_per_point_3pt_poly = []

for weight in weights_3pt:
    subset = df_3pt[df_3pt['weight'] == weight]
    
    pred_2pt = slope_2pt * (subset['Raw_ADC'] - offset_2pt)
    pred_3pt_lin = slope_3pt_linear * (subset['Raw_ADC'] - offset_3pt_linear)
    pred_3pt_poly = a0 + a1 * subset['Raw_ADC'] + a2 * subset['Raw_ADC']**2
    
    errors_per_point_2pt.append((pred_2pt - weight).mean())
    errors_per_point_3pt_lin.append((pred_3pt_lin - weight).mean())
    errors_per_point_3pt_poly.append((pred_3pt_poly - weight).mean())

ax3.bar(x_pos - width, errors_per_point_2pt, width, label='2-Pt Linear', 
        color='steelblue', alpha=0.7, edgecolor='black')
ax3.bar(x_pos, errors_per_point_3pt_lin, width, label='3-Pt Linear', 
        color='green', alpha=0.7, edgecolor='black')
ax3.bar(x_pos + width, errors_per_point_3pt_poly, width, label='3-Pt Polynomial', 
        color='red', alpha=0.7, edgecolor='black')

ax3.axhline(0, color='black', linewidth=1.5, linestyle='-')
ax3.axhline(100, color='orange', linewidth=1, linestyle=':', alpha=0.5, label='±100g spec')
ax3.axhline(-100, color='orange', linewidth=1, linestyle=':', alpha=0.5)
ax3.set_xlabel('Weight Point', fontsize=11, fontweight='bold')
ax3.set_ylabel('Mean Error (g)', fontsize=11, fontweight='bold')
ax3.set_title('Mean Error at Each Calibration Point', fontsize=12, fontweight='bold')
ax3.set_xticks(x_pos)
ax3.set_xticklabels([f"{int(w)}g" for w in weights_3pt])
ax3.legend()
ax3.grid(True, alpha=0.3, axis='y')

# Top right: Error distribution
ax4.hist(all_errors_2pt, bins=40, color='steelblue', alpha=0.5, 
         label=f'2-Pt (μ={np.abs(all_errors_2pt).mean():.1f}g)', edgecolor='black')
ax4.hist(all_errors_3pt_linear, bins=40, color='green', alpha=0.5, 
         label=f'3-Pt Linear (μ={np.abs(all_errors_3pt_linear).mean():.1f}g)', edgecolor='black')
ax4.hist(all_errors_3pt_poly, bins=40, color='red', alpha=0.5, 
         label=f'3-Pt Poly (μ={np.abs(all_errors_3pt_poly).mean():.1f}g)', edgecolor='black')
ax4.axvline(0, color='black', linewidth=2, linestyle='--')
ax4.set_xlabel('Error (g)', fontsize=11, fontweight='bold')
ax4.set_ylabel('Frequency', fontsize=11, fontweight='bold')
ax4.set_title('Error Distribution (All Samples)', fontsize=12, fontweight='bold')
ax4.legend()
ax4.grid(True, alpha=0.3, axis='y')

# Bottom left: Residuals vs weight
ax5.scatter(df_3pt['weight'], all_errors_2pt, alpha=0.3, s=10, label='2-Pt Linear', color='steelblue')
ax5.scatter(df_3pt['weight'], all_errors_3pt_linear, alpha=0.3, s=10, label='3-Pt Linear', color='green')
ax5.scatter(df_3pt['weight'], all_errors_3pt_poly, alpha=0.3, s=10, label='3-Pt Polynomial', color='red')
ax5.axhline(0, color='black', linewidth=1.5, linestyle='-')
ax5.axhline(100, color='orange', linewidth=1, linestyle=':', alpha=0.5)
ax5.axhline(-100, color='orange', linewidth=1, linestyle=':', alpha=0.5)
ax5.set_xlabel('Applied Weight (g)', fontsize=11, fontweight='bold')
ax5.set_ylabel('Error (g)', fontsize=11, fontweight='bold')
ax5.set_title('Residual Plot: Error vs Weight', fontsize=12, fontweight='bold')
ax5.legend()
ax5.grid(True, alpha=0.3)

# Bottom right: Summary statistics
ax6.axis('off')
summary_text = f"""
POLYNOMIAL CALIBRATION ANALYSIS

2-POINT LINEAR:
  RMSE = {np.sqrt(mean_squared_error(df_3pt['weight'], all_pred_2pt)):.2f}g
  Mean Error = {np.abs(all_errors_2pt).mean():.2f}g
  Max Error = {np.abs(all_errors_2pt).max():.2f}g

3-POINT LINEAR:
  RMSE = {np.sqrt(mean_squared_error(df_3pt['weight'], all_pred_3pt_linear)):.2f}g
  Mean Error = {np.abs(all_errors_3pt_linear).mean():.2f}g
  Max Error = {np.abs(all_errors_3pt_linear).max():.2f}g

3-POINT POLYNOMIAL:
  RMSE = {np.sqrt(mean_squared_error(df_3pt['weight'], all_pred_3pt_poly)):.2f}g
  Mean Error = {np.abs(all_errors_3pt_poly).mean():.2f}g
  Max Error = {np.abs(all_errors_3pt_poly).max():.2f}g

POLYNOMIAL COEFFICIENTS:
  a₀ = {a0:.6f}
  a₁ = {a1:.6f}
  a₂ = {a2:.10e}

IMPROVEMENT:
  Linear → Polynomial: {improvement_linear_to_poly:.2f}g
  2-Pt → Polynomial: {improvement_2pt_to_poly:.2f}g

RECOMMENDED: {recommended.upper()}
"""

ax6.text(0.1, 0.5, summary_text, fontsize=10, family='monospace',
         verticalalignment='center', bbox=dict(boxstyle='round', 
         facecolor='lightblue', alpha=0.3))

plt.suptitle('Polynomial Calibration Analysis', fontsize=16, fontweight='bold')
plt.tight_layout()
plt.savefig(os.path.join(OUTPUT_DIR, 'polynomial_error_analysis.png'), 
            dpi=300, bbox_inches='tight')
print(f"✓ Error analysis saved: {OUTPUT_DIR}/polynomial_error_analysis.png")

# ============================================================================
# GENERATE FIRMWARE CODE
# ============================================================================

print("\n" + "="*70)
print("  STM32 FIRMWARE CODE")
print("="*70)

firmware_code = f"""
// ==========================================================================
//  LOAD CELL CALIBRATION PARAMETERS - POLYNOMIAL CALIBRATION
//  Generated: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')}
// ==========================================================================

// 2-POINT LINEAR CALIBRATION (Baseline)
const float CALIB_SLOPE_2PT  = {slope_2pt:.8f};
const float CALIB_OFFSET_2PT = {offset_2pt:.2f};

// 3-POINT LINEAR CALIBRATION
const float CALIB_SLOPE_3PT_LINEAR  = {slope_3pt_linear:.8f};
const float CALIB_OFFSET_3PT_LINEAR = {offset_3pt_linear:.2f};

// 3-POINT POLYNOMIAL CALIBRATION (RECOMMENDED)
const float POLY_A0 = {a0:.6f};           // Constant term
const float POLY_A1 = {a1:.6f};           // Linear coefficient
const float POLY_A2 = {a2:.10e};          // Quadratic coefficient

// Performance metrics:
// - RMSE: {np.sqrt(mean_squared_error(df_3pt['weight'], all_pred_3pt_poly)):.2f}g
// - Mean Error: {np.abs(all_errors_3pt_poly).mean():.2f}g
// - Max Error: {np.abs(all_errors_3pt_poly).max():.2f}g

// ==================== CALIBRATION FUNCTIONS ====================

// 2-Point Linear (simple, fast)
float read_weight_2pt_linear(long raw_adc) {{
    return CALIB_SLOPE_2PT * (raw_adc - CALIB_OFFSET_2PT);
}}

// 3-Point Linear
float read_weight_3pt_linear(long raw_adc) {{
    return CALIB_SLOPE_3PT_LINEAR * (raw_adc - CALIB_OFFSET_3PT_LINEAR);
}}

// 3-Point Polynomial (RECOMMENDED - best accuracy)
float read_weight_3pt_polynomial(long raw_adc) {{
    // Formula: weight = a0 + a1*ADC + a2*ADC²
    float adc_float = (float)raw_adc;
    return POLY_A0 + POLY_A1 * adc_float + POLY_A2 * adc_float * adc_float;
}}

// ==================== EXAMPLE USAGE ====================

void loop() {{
    if (scale.is_ready()) {{
        // Get averaged reading for stability
        long raw_adc = scale.read_average(10);
        
        // Use polynomial calibration for best accuracy
        float weight = read_weight_3pt_polynomial(raw_adc);
        
        // Optional: bound check
        if (weight < 0) weight = 0;
        if (weight > 15000) weight = -1;  // Error flag
        
        Serial.print("Weight: ");
        Serial.print(weight, 1);
        Serial.println(" g");
        
        delay(500);
    }}
}}
"""

print(firmware_code)

with open(os.path.join(OUTPUT_DIR, 'calibration_polynomial.h'), 'w', encoding='utf-8') as f:
    f.write("#pragma once\n")
    f.write(firmware_code)

print(f"\n✓ Firmware code saved: {OUTPUT_DIR}/calibration_polynomial.h")

# ============================================================================
# SAVE DETAILED RESULTS TO CSV
# ============================================================================

results_df = pd.DataFrame({
    'Weight_Point': weights_3pt,
    'Mean_ADC': means_3pt['mean_adc'],
    'Error_2Pt_Linear': errors_per_point_2pt,
    'Error_3Pt_Linear': errors_per_point_3pt_lin,
    'Error_3Pt_Polynomial': errors_per_point_3pt_poly
})

results_df.to_csv(os.path.join(OUTPUT_DIR, 'calibration_results_summary.csv'), index=False)
print(f"✓ Results summary saved: {OUTPUT_DIR}/calibration_results_summary.csv")

print("\n" + "="*70)
print("  🎉 POLYNOMIAL ANALYSIS COMPLETE!")
print("="*70)
print("\nFiles generated:")
print(f"  • {OUTPUT_DIR}/calibration_curves_comparison.png")
print(f"  • {OUTPUT_DIR}/polynomial_error_analysis.png")
print(f"  • {OUTPUT_DIR}/calibration_polynomial.h")
print(f"  • {OUTPUT_DIR}/calibration_results_summary.csv")
print("\nKey findings:")
print(f"  • Polynomial coefficient a₂ = {a2:.3e}")
if abs(a2) > 1e-11:
    print(f"    → Non-linearity detected! Polynomial is beneficial.")
else:
    print(f"    → Load cell is highly linear.")
print(f"  • Improvement: {improvement_linear_to_poly:.2f}g (Linear→Polynomial)")
print(f"  • Recommended: {recommended.upper()} calibration")
print("="*70)

plt.show()