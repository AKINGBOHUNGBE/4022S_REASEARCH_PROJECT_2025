#!/usr/bin/env python3
"""
Calibration Analyzer for Load Cell Data
Generates 2-point, 3-point, and piecewise calibrations
Produces plots and firmware-ready constants

Usage:
    python calibration_analyzer.py calibration_data_YYYYMMDD_HHMMSS.csv
"""

import sys
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy import stats
from datetime import datetime

def load_data(filename):
    """Load calibration CSV and compute statistics per weight point"""
    df = pd.read_csv(filename)
    
    # Group by weight and calculate mean ADC for each weight
    grouped = df.groupby('Weight_g')['Raw_ADC'].agg(['mean', 'std', 'count'])
    grouped = grouped.reset_index()
    grouped.columns = ['Weight_g', 'ADC_mean', 'ADC_std', 'Sample_count']
    
    # Sort by weight
    grouped = grouped.sort_values('Weight_g').reset_index(drop=True)
    
    print("\n=== Calibration Points ===")
    print(grouped.to_string(index=False))
    print(f"\nTotal calibration points: {len(grouped)}")
    
    return grouped, df

def fit_2point_calibration(data):
    """2-point calibration using min and max weights"""
    min_point = data.iloc[0]
    max_point = data.iloc[-1]
    
    w1, adc1 = min_point['Weight_g'], min_point['ADC_mean']
    w2, adc2 = max_point['Weight_g'], max_point['ADC_mean']
    
    # Linear fit: weight = slope * (ADC - offset)
    slope = (w2 - w1) / (adc2 - adc1)
    offset = adc1 - (w1 / slope)
    
    # Alternative form: weight = m*ADC + b
    m = slope
    b = -slope * offset
    
    # R-squared
    weights = data['Weight_g'].values
    adcs = data['ADC_mean'].values
    predicted = m * adcs + b
    r_squared = 1 - (np.sum((weights - predicted)**2) / np.sum((weights - weights.mean())**2))
    
    return {
        'name': '2-Point Linear',
        'points_used': [0, len(data)-1],
        'slope': m,
        'offset_adc': offset,
        'intercept': b,
        'r_squared': r_squared,
        'formula': f'weight = {m:.10f} * ADC + ({b:.6f})'
    }

def fit_3point_calibration(data):
    """3-point calibration using min, mid, and max weights"""
    if len(data) < 3:
        return None
    
    # Use first, middle, last points
    indices = [0, len(data)//2, len(data)-1]
    points = data.iloc[indices]
    
    # Least squares fit
    adcs = points['ADC_mean'].values
    weights = points['Weight_g'].values
    
    # weight = m*ADC + b
    m, b = np.polyfit(adcs, weights, 1)
    
    # R-squared on ALL points
    all_adcs = data['ADC_mean'].values
    all_weights = data['Weight_g'].values
    predicted = m * all_adcs + b
    r_squared = 1 - (np.sum((all_weights - predicted)**2) / np.sum((all_weights - all_weights.mean())**2))
    
    return {
        'name': '3-Point Linear',
        'points_used': indices,
        'slope': m,
        'intercept': b,
        'r_squared': r_squared,
        'formula': f'weight = {m:.10f} * ADC + ({b:.6f})'
    }

def fit_piecewise_calibration(data):
    """Piecewise linear calibration using all points"""
    n_points = len(data)
    segments = []
    
    for i in range(n_points - 1):
        w1 = data.iloc[i]['Weight_g']
        w2 = data.iloc[i+1]['Weight_g']
        adc1 = data.iloc[i]['ADC_mean']
        adc2 = data.iloc[i+1]['ADC_mean']
        
        # Linear segment: weight = slope * ADC + offset
        slope = (w2 - w1) / (adc2 - adc1)
        offset = w1 - slope * adc1
        
        # Boundary (use midpoint between segments)
        adc_low = adc1
        if i == n_points - 2:
            adc_high = 1e12  # Infinity for last segment
        else:
            adc_high = (adc2 + data.iloc[i+2]['ADC_mean']) / 2
        
        segments.append({
            'segment': i,
            'weight_range': f"{w1:.0f} - {w2:.0f}g",
            'adc_low': adc_low,
            'adc_high': adc_high,
            'slope': slope,
            'offset': offset
        })
    
    return {
        'name': 'Piecewise Linear',
        'segments': segments,
        'n_segments': len(segments)
    }

def evaluate_calibration(data, cal, raw_df=None):
    """Calculate residual errors for a calibration method"""
    weights_actual = data['Weight_g'].values
    adcs = data['ADC_mean'].values
    
    if cal['name'] == 'Piecewise Linear':
        # Predict using piecewise
        weights_pred = []
        for adc in adcs:
            # Find segment
            for seg in cal['segments']:
                if seg['adc_low'] <= adc < seg['adc_high']:
                    w = seg['slope'] * adc + seg['offset']
                    weights_pred.append(w)
                    break
        weights_pred = np.array(weights_pred)
    else:
        # Linear models
        weights_pred = cal['slope'] * adcs + cal['intercept']
    
    errors = weights_pred - weights_actual
    
    return {
        'mean_abs_error': np.mean(np.abs(errors)),
        'max_error': np.max(np.abs(errors)),
        'rms_error': np.sqrt(np.mean(errors**2)),
        'errors': errors,
        'weights_pred': weights_pred
    }

def plot_calibration_curves(data, calibrations, results, output_prefix):
    """Plot calibration curves for all methods"""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))
    
    # Plot 1: Calibration curves
    ax1.scatter(data['ADC_mean'], data['Weight_g'], 
                s=80, alpha=0.6, color='black', label='Calibration Data', zorder=3)
    
    colors = ['blue', 'green', 'red']
    for i, (cal, result, color) in enumerate(zip(calibrations, results, colors)):
        adcs_fit = np.linspace(data['ADC_mean'].min(), data['ADC_mean'].max(), 200)
        
        if cal['name'] == 'Piecewise Linear':
            weights_fit = []
            for adc in adcs_fit:
                for seg in cal['segments']:
                    if seg['adc_low'] <= adc < seg['adc_high']:
                        weights_fit.append(seg['slope'] * adc + seg['offset'])
                        break
            weights_fit = np.array(weights_fit)
        else:
            weights_fit = cal['slope'] * adcs_fit + cal['intercept']
        
        # Format R² value properly (handle N/A for piecewise)
        r_squared = cal.get('r_squared', None)
        if r_squared is not None:
            label = f"{cal['name']} (R²={r_squared:.6f})"
        else:
            label = f"{cal['name']}"
        
        ax1.plot(adcs_fit, weights_fit, color=color, linewidth=2, 
                label=label, alpha=0.8)
    
    ax1.set_xlabel('ADC Counts', fontsize=12, fontweight='bold')
    ax1.set_ylabel('Weight (g)', fontsize=12, fontweight='bold')
    ax1.set_title('Calibration Curves Comparison', fontsize=14, fontweight='bold')
    ax1.legend(loc='upper left')
    ax1.grid(True, alpha=0.3)
    
    # Plot 2: Residual errors
    width = 0.25
    x = np.arange(len(data))
    
    for i, (cal, result, color) in enumerate(zip(calibrations, results, colors)):
        ax2.bar(x + i*width, result['errors'], width, label=cal['name'], 
                color=color, alpha=0.7)
    
    ax2.axhline(y=100, color='red', linestyle='--', linewidth=1, label='±100g Spec', alpha=0.6)
    ax2.axhline(y=-100, color='red', linestyle='--', linewidth=1, alpha=0.6)
    ax2.axhline(y=0, color='black', linestyle='-', linewidth=0.5)
    
    ax2.set_xlabel('Calibration Point Index', fontsize=12, fontweight='bold')
    ax2.set_ylabel('Error (g)', fontsize=12, fontweight='bold')
    ax2.set_title('Residual Errors at Calibration Points', fontsize=14, fontweight='bold')
    ax2.set_xticks(x + width)
    ax2.set_xticklabels([f"{int(w)}g" for w in data['Weight_g']], rotation=45, ha='right')
    ax2.legend()
    ax2.grid(True, alpha=0.3, axis='y')
    
    plt.tight_layout()
    plt.savefig(f"{output_prefix}_calibration_comparison.png", dpi=300, bbox_inches='tight')
    print(f"\n✓ Saved: {output_prefix}_calibration_comparison.png")
    plt.show()

def generate_firmware_code(calibrations, output_prefix):
    """Generate C code for firmware"""
    output_file = f"{output_prefix}_firmware_constants.txt"
    
    with open(output_file, 'w') as f:
        f.write("// ============================================================================\n")
        f.write("// CALIBRATION CONSTANTS FOR STM32WL55 FIRMWARE\n")
        f.write(f"// Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("// ============================================================================\n\n")
        
        # 2-point
        cal_2pt = calibrations[0]
        f.write("// --- 2-Point Linear Calibration ---\n")
        f.write(f"const double CAL_2PT_SLOPE  = {cal_2pt['slope']:.12f};\n")
        f.write(f"const double CAL_2PT_OFFSET = {cal_2pt['intercept']:.6f};\n")
        f.write(f"// Formula: weight_g = CAL_2PT_SLOPE * raw_adc + CAL_2PT_OFFSET\n\n")
        
        # 3-point
        cal_3pt = calibrations[1]
        f.write("// --- 3-Point Linear Calibration ---\n")
        f.write(f"const double CAL_3PT_SLOPE  = {cal_3pt['slope']:.12f};\n")
        f.write(f"const double CAL_3PT_OFFSET = {cal_3pt['intercept']:.6f};\n")
        f.write(f"// Formula: weight_g = CAL_3PT_SLOPE * raw_adc + CAL_3PT_OFFSET\n\n")
        
        # Piecewise
        cal_pw = calibrations[2]
        f.write("// --- Piecewise Linear Calibration ---\n")
        f.write(f"#define N_PW_SEGMENTS {cal_pw['n_segments']}\n\n")
        f.write("typedef struct {\n")
        f.write("  double adc_low;\n")
        f.write("  double adc_high;\n")
        f.write("  double slope;\n")
        f.write("  double offset;\n")
        f.write("} PW_Segment;\n\n")
        f.write("PW_Segment piecewise_cal[N_PW_SEGMENTS] = {\n")
        
        for seg in cal_pw['segments']:
            adc_high_str = "1e12" if seg['adc_high'] >= 1e11 else f"{seg['adc_high']:.2f}"
            f.write(f"  {{ {seg['adc_low']:.2f}, {adc_high_str}, "
                   f"{seg['slope']:.12f}, {seg['offset']:.6f} }},  // Seg {seg['segment']}: {seg['weight_range']}\n")
        
        f.write("};\n\n")
        f.write("// Usage:\n")
        f.write("// for (int i = 0; i < N_PW_SEGMENTS; i++) {\n")
        f.write("//   if (adc >= piecewise_cal[i].adc_low && adc < piecewise_cal[i].adc_high) {\n")
        f.write("//     weight_g = piecewise_cal[i].slope * adc + piecewise_cal[i].offset;\n")
        f.write("//     break;\n")
        f.write("//   }\n")
        f.write("// }\n")
    
    print(f"✓ Saved: {output_file}")

def main():
    if len(sys.argv) < 2:
        print("Usage: python calibration_analyzer.py <calibration_data.csv>")
        sys.exit(1)
    
    filename = sys.argv[1]
    
    print("\n" + "="*70)
    print("   CALIBRATION ANALYZER")
    print("="*70)
    print(f"Input file: {filename}")
    
    # Load data
    data, raw_df = load_data(filename)
    
    if len(data) < 2:
        print("ERROR: Need at least 2 calibration points!")
        sys.exit(1)
    
    # Generate calibrations
    print("\n=== Generating Calibration Models ===")
    
    cal_2pt = fit_2point_calibration(data)
    r2_str = f"{cal_2pt['r_squared']:.10f}" if 'r_squared' in cal_2pt else 'N/A'
    print(f"✓ 2-Point: {cal_2pt['formula']}")
    print(f"  R² = {r2_str}")
    
    cal_3pt = fit_3point_calibration(data)
    if cal_3pt:
        r2_str = f"{cal_3pt['r_squared']:.10f}" if 'r_squared' in cal_3pt else 'N/A'
        print(f"✓ 3-Point: {cal_3pt['formula']}")
        print(f"  R² = {r2_str}")
    
    cal_pw = fit_piecewise_calibration(data)
    print(f"✓ Piecewise: {cal_pw['n_segments']} segments")
    
    calibrations = [cal_2pt, cal_3pt, cal_pw]
    
    # Evaluate errors
    print("\n=== Residual Error Analysis ===")
    results = []
    
    for cal in calibrations:
        result = evaluate_calibration(data, cal, raw_df)
        results.append(result)
        
        print(f"\n{cal['name']}:")
        print(f"  Mean Abs Error: {result['mean_abs_error']:.2f} g")
        print(f"  Max Error:      {result['max_error']:.2f} g")
        print(f"  RMS Error:      {result['rms_error']:.2f} g")
        
        spec_violations = np.sum(np.abs(result['errors']) > 100)
        print(f"  Spec violations (>100g): {spec_violations}/{len(data)}")
    
    # Generate plots
    output_prefix = filename.replace('.csv', '')
    plot_calibration_curves(data, calibrations, results, output_prefix)
    
    # Generate firmware code
    generate_firmware_code(calibrations, output_prefix)
    
    # Summary table
    print("\n=== SUMMARY TABLE ===")
    # Format R² values properly
    r_squared_values = []
    for cal in calibrations:
        r2 = cal.get('r_squared', None)
        if r2 is not None:
            r_squared_values.append(f"{r2:.8f}")
        else:
            r_squared_values.append('N/A')
    
    summary_df = pd.DataFrame({
        'Method': [cal['name'] for cal in calibrations],
        'Mean Abs Error (g)': [r['mean_abs_error'] for r in results],
        'Max Error (g)': [r['max_error'] for r in results],
        'RMS Error (g)': [r['rms_error'] for r in results],
        'R²': r_squared_values
    })
    print(summary_df.to_string(index=False))
    
    print("\n" + "="*70)
    print("Analysis complete!")
    print("="*70)

if __name__ == "__main__":
    main()