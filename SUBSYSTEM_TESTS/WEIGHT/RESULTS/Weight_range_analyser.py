"""
Weight Range Accuracy Analyzer
Creates error graphs showing accuracy across weight range
"""

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import sys
import os

# ============================================================================
# CONFIGURATION
# ============================================================================

# Accuracy specification limits
SPEC_LIMIT_G = 150  # ±150g specification
BEEHIVE_SPEC_LIMIT_G = 100  # ±100g for beehive monitoring

# ============================================================================
# DATA LOADING
# ============================================================================

def load_data(filename):
    """Load weight range test data"""
    print(f"Loading data from {filename}...")
    
    if not os.path.exists(filename):
        print(f"[ERROR] File not found: {filename}")
        sys.exit(1)
    
    df = pd.read_csv(filename)
    
    # Check if this is a samples file or summary file
    if 'avg_error_g' in df.columns:
        # This is already a summary file
        print(f"  Loaded {len(df)} weight points (summary file)")
        print(f"  Weight range: {df['known_weight_g'].min():.1f}g to {df['known_weight_g'].max():.1f}g")
    else:
        # This is a samples file - need to create summary
        print(f"  Detected samples file with {len(df)} total samples")
        print(f"  Creating summary statistics...")
        
        # Group by weight and calculate statistics
        summary_list = []
        for weight, group in df.groupby('known_weight_g'):
            measured = group['measured_weight_g'].values
            errors = group['error_g'].values
            
            summary_list.append({
                'known_weight_g': weight,
                'avg_measured_g': np.mean(measured),
                'avg_error_g': np.mean(errors),
                'error_pct': (np.mean(errors) / weight * 100) if weight > 0 else 0
            })
        
        df = pd.DataFrame(summary_list)
        print(f"  Created summary with {len(df)} weight points")
        print(f"  Weight range: {df['known_weight_g'].min():.1f}g to {df['known_weight_g'].max():.1f}g")
    
    print()
    return df

# ============================================================================
# ANALYSIS
# ============================================================================

def print_statistics(df):
    """Print summary statistics"""
    
    print("\n" + "=" * 80)
    print("WEIGHT RANGE ACCURACY ANALYSIS")
    print("=" * 80)
    
    print(f"\n{'Known Weight':<15} {'Measured':<15} {'Error':<15} {'Error %':<15} {'Status':<10}")
    print("-" * 80)
    
    for _, row in df.iterrows():
        abs_error = abs(row['avg_error_g'])
        
        if abs_error < BEEHIVE_SPEC_LIMIT_G:
            status = "✓ GOOD"
        elif abs_error < SPEC_LIMIT_G:
            status = "⚠ FAIR"
        else:
            status = "✗ POOR"
        
        print(f"{row['known_weight_g']:<15.1f} "
              f"{row['avg_measured_g']:<15.2f} "
              f"{row['avg_error_g']:<+15.2f} "
              f"{row['error_pct']:<+15.2f}% "
              f"{status}")
    
    print("=" * 80)
    
    # Overall statistics
    print("\nOVERALL STATISTICS:")
    print("-" * 80)
    abs_errors = df['avg_error_g'].abs()
    print(f"  Maximum absolute error:  {abs_errors.max():.2f}g")
    print(f"  Mean absolute error:     {abs_errors.mean():.2f}g")
    print(f"  Standard deviation:      {df['avg_error_g'].std():.2f}g")
    print(f"  RMS error:               {np.sqrt((df['avg_error_g']**2).mean()):.2f}g")
    
    # Count pass/fail
    good_count = len(df[abs_errors < BEEHIVE_SPEC_LIMIT_G])
    fair_count = len(df[(abs_errors >= BEEHIVE_SPEC_LIMIT_G) & (abs_errors < SPEC_LIMIT_G)])
    poor_count = len(df[abs_errors >= SPEC_LIMIT_G])
    
    print(f"\n  Within ±{BEEHIVE_SPEC_LIMIT_G}g (GOOD):  {good_count}/{len(df)} ({good_count/len(df)*100:.1f}%)")
    print(f"  Within ±{SPEC_LIMIT_G}g (FAIR):  {fair_count}/{len(df)} ({fair_count/len(df)*100:.1f}%)")
    print(f"  Outside ±{SPEC_LIMIT_G}g (POOR): {poor_count}/{len(df)} ({poor_count/len(df)*100:.1f}%)")
    
    print("=" * 80)

# ============================================================================
# PLOTTING
# ============================================================================

def plot_error_analysis(df):
    """Create comprehensive error analysis plots"""
    
    fig, axes = plt.subplots(2, 2, figsize=(16, 12))
    
    weights = df['known_weight_g'].values
    errors = df['avg_error_g'].values
    error_pcts = df['error_pct'].values
    abs_errors = np.abs(errors)
    
    # ========================================================================
    # Plot 1: Absolute Error vs Weight
    # ========================================================================
    ax1 = axes[0, 0]
    
    # Plot error line
    ax1.plot(weights, errors, 'o-', linewidth=2.5, markersize=8, 
             color='#1976D2', label='Measured Error')
    
    # Add zero reference line
    ax1.axhline(y=0, color='black', linewidth=2, linestyle='-', 
                label='Perfect (0g error)', zorder=1)
    
    # Add specification limits
    ax1.axhline(y=BEEHIVE_SPEC_LIMIT_G, color='orange', linewidth=2, 
                linestyle='--', label=f'±{BEEHIVE_SPEC_LIMIT_G}g (Beehive Spec)', alpha=0.7)
    ax1.axhline(y=-BEEHIVE_SPEC_LIMIT_G, color='orange', linewidth=2, 
                linestyle='--', alpha=0.7)
    
    ax1.axhline(y=SPEC_LIMIT_G, color='red', linewidth=2, 
                linestyle='--', label=f'±{SPEC_LIMIT_G}g (General Spec)', alpha=0.7)
    ax1.axhline(y=-SPEC_LIMIT_G, color='red', linewidth=2, 
                linestyle='--', alpha=0.7)
    
    # Fill specification zones
    ax1.fill_between(weights, -BEEHIVE_SPEC_LIMIT_G, BEEHIVE_SPEC_LIMIT_G, 
                     color='green', alpha=0.1, label='Good Zone')
    ax1.fill_between(weights, -SPEC_LIMIT_G, -BEEHIVE_SPEC_LIMIT_G, 
                     color='yellow', alpha=0.1)
    ax1.fill_between(weights, BEEHIVE_SPEC_LIMIT_G, SPEC_LIMIT_G, 
                     color='yellow', alpha=0.1, label='Fair Zone')
    
    ax1.set_xlabel('Known Weight (g)', fontsize=13, fontweight='bold')
    ax1.set_ylabel('Error (g)', fontsize=13, fontweight='bold')
    ax1.set_title('Measurement Error vs Weight', fontsize=14, fontweight='bold', pad=15)
    ax1.legend(loc='best', fontsize=10)
    ax1.grid(True, alpha=0.3, linestyle='--')
    
    # Add value labels
    for w, e in zip(weights, errors):
        ax1.annotate(f'{e:+.1f}g', xy=(w, e), xytext=(0, 10), 
                    textcoords='offset points', ha='center', 
                    fontsize=9, fontweight='bold')
    
    # ========================================================================
    # Plot 2: Error Percentage vs Weight
    # ========================================================================
    ax2 = axes[0, 1]
    
    ax2.plot(weights, error_pcts, 'o-', linewidth=2.5, markersize=8, 
             color='#D32F2F', label='Error %')
    
    ax2.axhline(y=0, color='black', linewidth=2, linestyle='-', 
                label='Perfect (0% error)')
    
    # Calculate percentage limits based on weight
    spec_pct_at_min = (BEEHIVE_SPEC_LIMIT_G / weights[0] * 100) if weights[0] > 0 else 0
    spec_pct_at_max = (BEEHIVE_SPEC_LIMIT_G / weights[-1] * 100) if weights[-1] > 0 else 0
    
    ax2.axhline(y=5, color='orange', linewidth=2, linestyle='--', 
                label='±5% reference', alpha=0.7)
    ax2.axhline(y=-5, color='orange', linewidth=2, linestyle='--', alpha=0.7)
    
    ax2.set_xlabel('Known Weight (g)', fontsize=13, fontweight='bold')
    ax2.set_ylabel('Error (%)', fontsize=13, fontweight='bold')
    ax2.set_title('Measurement Error Percentage vs Weight', fontsize=14, fontweight='bold', pad=15)
    ax2.legend(loc='best', fontsize=10)
    ax2.grid(True, alpha=0.3, linestyle='--')
    
    # Add value labels
    for w, e in zip(weights, error_pcts):
        ax2.annotate(f'{e:+.2f}%', xy=(w, e), xytext=(0, 10), 
                    textcoords='offset points', ha='center', 
                    fontsize=9, fontweight='bold')
    
    # ========================================================================
    # Plot 3: Absolute Error vs Weight (Bar Chart)
    # ========================================================================
    ax3 = axes[1, 0]
    
    # Color bars based on error magnitude
    colors = []
    for err in abs_errors:
        if err < BEEHIVE_SPEC_LIMIT_G:
            colors.append('#4CAF50')  # Green
        elif err < SPEC_LIMIT_G:
            colors.append('#FFC107')  # Yellow
        else:
            colors.append('#F44336')  # Red
    
    bars = ax3.bar(range(len(weights)), abs_errors, color=colors, 
                   alpha=0.8, edgecolor='black', linewidth=1.5)
    
    # Add specification lines
    ax3.axhline(y=BEEHIVE_SPEC_LIMIT_G, color='orange', linewidth=2, 
                linestyle='--', label=f'{BEEHIVE_SPEC_LIMIT_G}g (Beehive Spec)')
    ax3.axhline(y=SPEC_LIMIT_G, color='red', linewidth=2, 
                linestyle='--', label=f'{SPEC_LIMIT_G}g (General Spec)')
    
    ax3.set_xlabel('Weight Test Point', fontsize=13, fontweight='bold')
    ax3.set_ylabel('Absolute Error (g)', fontsize=13, fontweight='bold')
    ax3.set_title('Absolute Error by Weight Point', fontsize=14, fontweight='bold', pad=15)
    ax3.set_xticks(range(len(weights)))
    ax3.set_xticklabels([f'{w:.0f}g' for w in weights], rotation=45, ha='right')
    ax3.legend(loc='best', fontsize=10)
    ax3.grid(True, alpha=0.3, axis='y', linestyle='--')
    
    # Add value labels on bars
    for bar, err in zip(bars, abs_errors):
        height = bar.get_height()
        ax3.text(bar.get_x() + bar.get_width()/2., height,
                f'{err:.1f}g', ha='center', va='bottom', 
                fontsize=10, fontweight='bold')
    
    # ========================================================================
    # Plot 4: Linearity Check (Measured vs Known)
    # ========================================================================
    ax4 = axes[1, 1]
    
    measured = df['avg_measured_g'].values
    
    # Plot measured vs known
    ax4.plot(weights, measured, 'o-', linewidth=2.5, markersize=8, 
             color='#7B1FA2', label='Measured Weight')
    
    # Plot perfect line
    ax4.plot(weights, weights, '--', linewidth=2.5, color='black', 
             label='Perfect (1:1)', alpha=0.7)
    
    # Calculate R² for linearity
    from sklearn.metrics import r2_score
    r2 = r2_score(weights, measured)
    
    ax4.set_xlabel('Known Weight (g)', fontsize=13, fontweight='bold')
    ax4.set_ylabel('Measured Weight (g)', fontsize=13, fontweight='bold')
    ax4.set_title(f'Linearity Check (R² = {r2:.6f})', fontsize=14, fontweight='bold', pad=15)
    ax4.legend(loc='best', fontsize=10)
    ax4.grid(True, alpha=0.3, linestyle='--')
    
    # Add R² annotation box
    textstr = f'Linearity:\nR² = {r2:.6f}\n'
    if r2 > 0.9999:
        textstr += 'Excellent'
    elif r2 > 0.999:
        textstr += 'Good'
    elif r2 > 0.99:
        textstr += 'Fair'
    else:
        textstr += 'Poor'
    
    ax4.text(0.05, 0.95, textstr, transform=ax4.transAxes, 
            fontsize=11, verticalalignment='top',
            bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.8))
    
    plt.tight_layout()
    return fig

def plot_simple_error_graph(df):
    """Create a simple, clear error graph"""
    
    fig, ax = plt.subplots(figsize=(14, 8))
    
    weights = df['known_weight_g'].values
    errors = df['avg_error_g'].values
    
    # Main error line with markers
    ax.plot(weights, errors, 'o-', linewidth=3, markersize=10, 
            color='#1976D2', label='Measurement Error', zorder=3)
    
    # Zero reference
    ax.axhline(y=0, color='black', linewidth=2.5, linestyle='-', 
               label='Perfect Accuracy (0g error)', zorder=2)
    
    # Specification zones
    ax.fill_between(weights, -BEEHIVE_SPEC_LIMIT_G, BEEHIVE_SPEC_LIMIT_G, 
                    color='green', alpha=0.15, label=f'Good Zone (±{BEEHIVE_SPEC_LIMIT_G}g)', zorder=1)
    ax.fill_between(weights, -SPEC_LIMIT_G, -BEEHIVE_SPEC_LIMIT_G, 
                    color='yellow', alpha=0.15, zorder=1)
    ax.fill_between(weights, BEEHIVE_SPEC_LIMIT_G, SPEC_LIMIT_G, 
                    color='yellow', alpha=0.15, label=f'Fair Zone (±{SPEC_LIMIT_G}g)', zorder=1)
    
    # Specification lines
    ax.axhline(y=BEEHIVE_SPEC_LIMIT_G, color='orange', linewidth=2, 
               linestyle='--', alpha=0.8, zorder=2)
    ax.axhline(y=-BEEHIVE_SPEC_LIMIT_G, color='orange', linewidth=2, 
               linestyle='--', alpha=0.8, zorder=2)
    ax.axhline(y=SPEC_LIMIT_G, color='red', linewidth=2, 
               linestyle='--', alpha=0.8, zorder=2)
    ax.axhline(y=-SPEC_LIMIT_G, color='red', linewidth=2, 
               linestyle='--', alpha=0.8, zorder=2)
    
    # Labels and formatting
    ax.set_xlabel('Applied Weight (g)', fontsize=14, fontweight='bold')
    ax.set_ylabel('Measurement Error (g)', fontsize=14, fontweight='bold')
    ax.set_title('Load Cell Accuracy Across Weight Range\n(Error = Measured - Actual)', 
                fontsize=16, fontweight='bold', pad=20)
    ax.legend(loc='best', fontsize=12, framealpha=0.9)
    ax.grid(True, alpha=0.3, linestyle='--', linewidth=1)
    
    # Add value labels with colored boxes
    for w, e in zip(weights, errors):
        # Determine label color based on error
        abs_e = abs(e)
        if abs_e < BEEHIVE_SPEC_LIMIT_G:
            bbox_color = '#4CAF50'  # Green
        elif abs_e < SPEC_LIMIT_G:
            bbox_color = '#FFC107'  # Yellow
        else:
            bbox_color = '#F44336'  # Red
        
        ax.annotate(f'{e:+.1f}g', xy=(w, e), xytext=(0, 15), 
                   textcoords='offset points', ha='center', 
                   fontsize=10, fontweight='bold',
                   bbox=dict(boxstyle='round,pad=0.5', 
                            facecolor=bbox_color, alpha=0.7, 
                            edgecolor='black', linewidth=1))
    
    # Add summary statistics box
    abs_errors = np.abs(errors)
    stats_text = f'Statistics:\n'
    stats_text += f'Max Error: {abs_errors.max():.1f}g\n'
    stats_text += f'Mean Error: {abs_errors.mean():.1f}g\n'
    stats_text += f'Std Dev: {np.std(errors):.1f}g'
    
    ax.text(0.02, 0.98, stats_text, transform=ax.transAxes, 
           fontsize=11, verticalalignment='top',
           bbox=dict(boxstyle='round', facecolor='white', 
                    alpha=0.9, edgecolor='black', linewidth=2))
    
    plt.tight_layout()
    return fig

# ============================================================================
# MAIN
# ============================================================================

def main():
    if len(sys.argv) < 2:
        print("Usage: python analyze_weight_range.py <csv_file>")
        print("\nYou can use either:")
        print("  - weight_range_summary_XXXXX.csv (preferred)")
        print("  - weight_range_samples_XXXXX.csv (will auto-calculate summary)")
        print("\nExample:")
        print("  python analyze_weight_range.py weight_range_summary_20250107_143022.csv")
        print("  python analyze_weight_range.py weight_range_samples_20250107_143022.csv")
        sys.exit(1)
    
    csv_file = sys.argv[1]
    
    print("\n" + "=" * 80)
    print("  WEIGHT RANGE ACCURACY ANALYZER")
    print("=" * 80)
    print()
    
    # Load data
    df = load_data(csv_file)
    
    # Print statistics
    print_statistics(df)
    
    # Generate plots
    print("\nGenerating plots...")
    
    # Simple error graph
    fig1 = plot_simple_error_graph(df)
    output1 = csv_file.replace('.csv', '_error_graph.png')
    fig1.savefig(output1, dpi=200, bbox_inches='tight')
    print(f"  ✓ Saved: {output1}")
    
    # Comprehensive analysis
    fig2 = plot_error_analysis(df)
    output2 = csv_file.replace('.csv', '_full_analysis.png')
    fig2.savefig(output2, dpi=200, bbox_inches='tight')
    print(f"  ✓ Saved: {output2}")
    
    # Recommendations
    print("\n" + "=" * 80)
    print("RECOMMENDATIONS")
    print("=" * 80)
    
    abs_errors = df['avg_error_g'].abs()
    max_error = abs_errors.max()
    mean_error = abs_errors.mean()
    
    # Find weight with worst error
    worst_idx = abs_errors.idxmax()
    worst_weight = df.loc[worst_idx, 'known_weight_g']
    worst_error = df.loc[worst_idx, 'avg_error_g']
    
    print(f"\nWorst performance at {worst_weight:.0f}g with {worst_error:+.1f}g error")
    
    if max_error < BEEHIVE_SPEC_LIMIT_G:
        print("\n✓ EXCELLENT: All measurements within beehive spec (±100g)")
        print("  → System ready for deployment")
    elif max_error < SPEC_LIMIT_G:
        print(f"\n⚠ ACCEPTABLE: All measurements within ±{SPEC_LIMIT_G}g")
        print("  → Acceptable for general use, but not ideal for beehive monitoring")
        print("  → Consider mechanical improvements for ±100g spec")
    else:
        print(f"\n✗ NEEDS IMPROVEMENT: Maximum error {max_error:.1f}g exceeds ±{SPEC_LIMIT_G}g")
        print("  → Action required:")
        print("    1. Check mechanical setup (binding, alignment)")
        print("    2. Verify calibration constants")
        print("    3. Run positional accuracy test")
        print("    4. Consider load cell replacement if issues persist")
    
    # Check for systematic error patterns
    if df['avg_error_g'].mean() > 20:
        print("\n⚠ Systematic positive bias detected")
        print("  → Scale consistently reads HIGH")
        print("  → Check calibration offset")
    elif df['avg_error_g'].mean() < -20:
        print("\n⚠ Systematic negative bias detected")
        print("  → Scale consistently reads LOW")
        print("  → Check calibration offset")
    
    # Check linearity
    from sklearn.metrics import r2_score
    measured = df['avg_measured_g'].values
    known = df['known_weight_g'].values
    r2 = r2_score(known, measured)
    
    if r2 < 0.999:
        print(f"\n⚠ Non-linearity detected (R² = {r2:.6f})")
        print("  → Consider 3-point calibration instead of 2-point")
    
    print("\n" + "=" * 80)
    print("ANALYSIS COMPLETE")
    print("=" * 80)
    print()
    
    # Show plots
    plt.show()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n[STOPPED] Analysis interrupted")
        sys.exit(0)
    except Exception as e:
        print(f"\n[ERROR] {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)