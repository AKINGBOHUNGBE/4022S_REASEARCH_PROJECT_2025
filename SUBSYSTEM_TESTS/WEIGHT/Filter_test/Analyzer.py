"""
Filter Comparison Analyzer
Compares all 4 filter types and shows deviation from known weights
"""

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from glob import glob
import sys
import os

# ============================================================================
# CONFIGURATION
# ============================================================================
FILTER_NAMES = {
    'NO_FILTER': 'No Filter (Raw)',
    'MEDIAN_ONLY': 'Median Filter Only',
    'MOVING_AVG_ONLY': 'Moving Average Only',
    'BOTH_FILTERS': 'Both Filters'
}

FILTER_COLORS = {
    'NO_FILTER': '#808080',        # Gray
    'MEDIAN_ONLY': '#2E86AB',      # Blue
    'MOVING_AVG_ONLY': '#A23B72',  # Purple
    'BOTH_FILTERS': '#F18F01'      # Orange
}

# ============================================================================
# DATA LOADING
# ============================================================================

def find_data_files():
    """Find all loadcell data files in current directory"""
    files = glob("loadcell_*.csv")
    
    # Organize by filter type
    data_files = {
        'NO_FILTER': None,
        'MEDIAN_ONLY': None,
        'MOVING_AVG_ONLY': None,
        'BOTH_FILTERS': None
    }
    
    for file in files:
        for filter_type in data_files.keys():
            if filter_type in file:
                data_files[filter_type] = file
                break
    
    return data_files

def load_all_data(data_files):
    """Load data from all CSV files"""
    datasets = {}
    
    for filter_type, filename in data_files.items():
        if filename and os.path.exists(filename):
            print(f"Loading {FILTER_NAMES[filter_type]}: {filename}")
            df = pd.read_csv(filename)
            datasets[filter_type] = df
        else:
            print(f"[WARNING] No data found for {FILTER_NAMES[filter_type]}")
    
    return datasets

# ============================================================================
# ANALYSIS FUNCTIONS
# ============================================================================

def calculate_statistics(datasets):
    """Calculate error statistics for each filter type"""
    stats = {}
    
    for filter_type, df in datasets.items():
        if df is not None and len(df) > 0:
            errors = df['error_g'].values
            measured = df['measured_weight_g'].values
            known = df['known_weight_g'].values
            
            stats[filter_type] = {
                'mean_error': np.mean(errors),
                'std_error': np.std(errors),
                'rmse': np.sqrt(np.mean(errors**2)),
                'max_error': np.max(np.abs(errors)),
                'accuracy': 100 * (1 - np.mean(np.abs(errors)) / np.mean(known))
            }
    
    return stats

def print_statistics(stats):
    """Print comparison statistics"""
    print("\n" + "=" * 80)
    print("FILTER PERFORMANCE COMPARISON")
    print("=" * 80)
    print()
    print(f"{'Filter Type':<25} {'Mean Error':<15} {'Std Dev':<15} {'RMSE':<15} {'Max Error':<15}")
    print("-" * 80)
    
    for filter_type, stat in stats.items():
        print(f"{FILTER_NAMES[filter_type]:<25} "
              f"{stat['mean_error']:>+8.3f}g      "
              f"{stat['std_error']:>8.3f}g      "
              f"{stat['rmse']:>8.3f}g      "
              f"{stat['max_error']:>8.3f}g")
    
    print("-" * 80)
    print()
    
    # Find best filter
    best_rmse = min(stats.items(), key=lambda x: x[1]['rmse'])
    best_std = min(stats.items(), key=lambda x: x[1]['std_error'])
    
    print("BEST PERFORMANCE:")
    print(f"  Lowest RMSE:    {FILTER_NAMES[best_rmse[0]]} ({best_rmse[1]['rmse']:.3f}g)")
    print(f"  Lowest Std Dev: {FILTER_NAMES[best_std[0]]} ({best_std[1]['std_error']:.3f}g)")
    print()
    
    # Improvement over no filter
    if 'NO_FILTER' in stats and 'BOTH_FILTERS' in stats:
        improvement = (1 - stats['BOTH_FILTERS']['std_error'] / stats['NO_FILTER']['std_error']) * 100
        print(f"IMPROVEMENT (Both Filters vs No Filter): {improvement:.1f}%")
    
    print("=" * 80)

# ============================================================================
# PLOTTING FUNCTIONS
# ============================================================================

def plot_weight_comparison(datasets):
    """Plot measured weight vs actual weight for all filters"""
    
    # Get unique known weights
    all_weights = set()
    for df in datasets.values():
        if df is not None:
            all_weights.update(df['known_weight_g'].unique())
    known_weights = sorted(all_weights)
    
    # Create subplots - one for each known weight
    n_weights = len(known_weights)
    fig, axes = plt.subplots(n_weights, 1, figsize=(14, 4 * n_weights))
    
    if n_weights == 1:
        axes = [axes]
    
    fig.suptitle('Measured Weight vs Actual Weight - All Filters', 
                 fontsize=16, fontweight='bold', y=0.995)
    
    for idx, known_weight in enumerate(known_weights):
        ax = axes[idx]
        
        # Plot actual weight as horizontal line
        ax.axhline(y=known_weight, color='black', linewidth=2, 
                   linestyle='--', label=f'Actual Weight ({known_weight}g)', zorder=10)
        
        # Plot each filter's measurements
        for filter_type, df in datasets.items():
            if df is not None:
                # Filter data for this weight
                weight_data = df[df['known_weight_g'] == known_weight].copy()
                
                if len(weight_data) > 0:
                    # Create x-axis as sample number
                    weight_data = weight_data.sort_values('elapsed_ms')
                    x = range(len(weight_data))
                    y = weight_data['measured_weight_g'].values
                    
                    ax.plot(x, y, 
                           label=FILTER_NAMES[filter_type],
                           color=FILTER_COLORS[filter_type],
                           alpha=0.7,
                           linewidth=1.5)
        
        ax.set_xlabel('Sample Number', fontsize=11)
        ax.set_ylabel('Weight (g)', fontsize=11)
        ax.set_title(f'Known Weight: {known_weight}g', fontsize=12, fontweight='bold')
        ax.legend(loc='best', fontsize=10)
        ax.grid(True, alpha=0.3)
        
        # Set y-axis limits with some padding
        all_values = []
        for df in datasets.values():
            if df is not None:
                weight_data = df[df['known_weight_g'] == known_weight]
                all_values.extend(weight_data['measured_weight_g'].values)
        
        if all_values:
            y_min = min(all_values)
            y_max = max(all_values)
            padding = (y_max - y_min) * 0.1
            ax.set_ylim(y_min - padding, y_max + padding)
    
    plt.tight_layout()
    return fig

def plot_error_comparison(datasets):
    """Plot error (deviation from actual) for all filters"""
    
    # Get unique known weights
    all_weights = set()
    for df in datasets.values():
        if df is not None:
            all_weights.update(df['known_weight_g'].unique())
    known_weights = sorted(all_weights)
    
    # Create subplots
    n_weights = len(known_weights)
    fig, axes = plt.subplots(n_weights, 1, figsize=(14, 4 * n_weights))
    
    if n_weights == 1:
        axes = [axes]
    
    fig.suptitle('Measurement Error (Deviation from Actual Weight)', 
                 fontsize=16, fontweight='bold', y=0.995)
    
    for idx, known_weight in enumerate(known_weights):
        ax = axes[idx]
        
        # Zero error line
        ax.axhline(y=0, color='black', linewidth=2, 
                   linestyle='--', label='Zero Error', zorder=10)
        
        # Plot each filter's error
        for filter_type, df in datasets.items():
            if df is not None:
                weight_data = df[df['known_weight_g'] == known_weight].copy()
                
                if len(weight_data) > 0:
                    weight_data = weight_data.sort_values('elapsed_ms')
                    x = range(len(weight_data))
                    y = weight_data['error_g'].values
                    
                    ax.plot(x, y,
                           label=FILTER_NAMES[filter_type],
                           color=FILTER_COLORS[filter_type],
                           alpha=0.7,
                           linewidth=1.5)
        
        ax.set_xlabel('Sample Number', fontsize=11)
        ax.set_ylabel('Error (g)', fontsize=11)
        ax.set_title(f'Error at {known_weight}g', fontsize=12, fontweight='bold')
        ax.legend(loc='best', fontsize=10)
        ax.grid(True, alpha=0.3)
    
    plt.tight_layout()
    return fig

def plot_error_statistics(stats):
    """Plot bar chart of error statistics"""
    
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    fig.suptitle('Error Statistics Comparison', fontsize=16, fontweight='bold')
    
    filter_types = list(stats.keys())
    filter_labels = [FILTER_NAMES[ft] for ft in filter_types]
    colors = [FILTER_COLORS[ft] for ft in filter_types]
    
    # Plot 1: Mean Error
    ax1 = axes[0, 0]
    mean_errors = [stats[ft]['mean_error'] for ft in filter_types]
    bars = ax1.bar(filter_labels, mean_errors, color=colors, alpha=0.7)
    ax1.axhline(y=0, color='black', linewidth=1, linestyle='--')
    ax1.set_ylabel('Mean Error (g)', fontsize=11)
    ax1.set_title('Mean Error (Bias)', fontsize=12, fontweight='bold')
    ax1.tick_params(axis='x', rotation=45)
    ax1.grid(True, alpha=0.3, axis='y')
    
    # Add value labels
    for bar, val in zip(bars, mean_errors):
        height = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width()/2., height,
                f'{val:+.2f}g', ha='center', va='bottom' if val >= 0 else 'top', fontsize=9)
    
    # Plot 2: Standard Deviation
    ax2 = axes[0, 1]
    std_errors = [stats[ft]['std_error'] for ft in filter_types]
    bars = ax2.bar(filter_labels, std_errors, color=colors, alpha=0.7)
    ax2.set_ylabel('Standard Deviation (g)', fontsize=11)
    ax2.set_title('Standard Deviation (Precision)', fontsize=12, fontweight='bold')
    ax2.tick_params(axis='x', rotation=45)
    ax2.grid(True, alpha=0.3, axis='y')
    
    for bar, val in zip(bars, std_errors):
        height = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width()/2., height,
                f'{val:.2f}g', ha='center', va='bottom', fontsize=9)
    
    # Plot 3: RMSE
    ax3 = axes[1, 0]
    rmse_values = [stats[ft]['rmse'] for ft in filter_types]
    bars = ax3.bar(filter_labels, rmse_values, color=colors, alpha=0.7)
    ax3.set_ylabel('RMSE (g)', fontsize=11)
    ax3.set_title('Root Mean Square Error', fontsize=12, fontweight='bold')
    ax3.tick_params(axis='x', rotation=45)
    ax3.grid(True, alpha=0.3, axis='y')
    
    for bar, val in zip(bars, rmse_values):
        height = bar.get_height()
        ax3.text(bar.get_x() + bar.get_width()/2., height,
                f'{val:.2f}g', ha='center', va='bottom', fontsize=9)
    
    # Plot 4: Max Error
    ax4 = axes[1, 1]
    max_errors = [stats[ft]['max_error'] for ft in filter_types]
    bars = ax4.bar(filter_labels, max_errors, color=colors, alpha=0.7)
    ax4.set_ylabel('Max Absolute Error (g)', fontsize=11)
    ax4.set_title('Maximum Error', fontsize=12, fontweight='bold')
    ax4.tick_params(axis='x', rotation=45)
    ax4.grid(True, alpha=0.3, axis='y')
    
    for bar, val in zip(bars, max_errors):
        height = bar.get_height()
        ax4.text(bar.get_x() + bar.get_width()/2., height,
                f'{val:.2f}g', ha='center', va='bottom', fontsize=9)
    
    plt.tight_layout()
    return fig

# ============================================================================
# MAIN
# ============================================================================

def main():
    print("\n" + "=" * 80)
    print("  FILTER COMPARISON ANALYZER")
    print("=" * 80)
    print()
    
    # Find data files
    print("Searching for data files...")
    data_files = find_data_files()
    
    # Check if we have all files
    missing = [FILTER_NAMES[ft] for ft, file in data_files.items() if file is None]
    if missing:
        print("\n[WARNING] Missing data files for:")
        for name in missing:
            print(f"  - {name}")
        print("\nMake sure to collect data for all 4 filter types!")
    
    found = {ft: file for ft, file in data_files.items() if file is not None}
    if not found:
        print("\n[ERROR] No data files found!")
        print("Expected files like: loadcell_NO_FILTER_*.csv")
        sys.exit(1)
    
    print(f"\nFound {len(found)} data files")
    print()
    
    # Load data
    datasets = load_all_data(data_files)
    
    if not datasets:
        print("[ERROR] No data loaded!")
        sys.exit(1)
    
    # Calculate statistics
    print("\nCalculating statistics...")
    stats = calculate_statistics(datasets)
    
    # Print statistics
    print_statistics(stats)
    
    # Generate plots
    print("\nGenerating comparison plots...")
    
    fig1 = plot_weight_comparison(datasets)
    fig1.savefig('filter_comparison_weights.png', dpi=150, bbox_inches='tight')
    print("  Saved: filter_comparison_weights.png")
    
    fig2 = plot_error_comparison(datasets)
    fig2.savefig('filter_comparison_errors.png', dpi=150, bbox_inches='tight')
    print("  Saved: filter_comparison_errors.png")
    
    fig3 = plot_error_statistics(stats)
    fig3.savefig('filter_comparison_statistics.png', dpi=150, bbox_inches='tight')
    print("  Saved: filter_comparison_statistics.png")
    
    # Show plots
    print("\nDisplaying plots...")
    plt.show()
    
    print("\n" + "=" * 80)
    print("ANALYSIS COMPLETE")
    print("=" * 80)
    print()
    
    # Recommendations
    if 'BOTH_FILTERS' in stats and 'NO_FILTER' in stats:
        improvement = (1 - stats['BOTH_FILTERS']['std_error'] / stats['NO_FILTER']['std_error']) * 100
        print("RECOMMENDATION:")
        if improvement > 70:
            print(f"  ✓ Both filters provide excellent improvement ({improvement:.1f}% noise reduction)")
            print(f"  ✓ Use BOTH FILTERS (Version 4) for best performance")
        elif improvement > 40:
            print(f"  ✓ Filters provide good improvement ({improvement:.1f}% noise reduction)")
            print(f"  ✓ Consider using BOTH FILTERS for better accuracy")
        else:
            print(f"  ! Limited improvement ({improvement:.1f}% noise reduction)")
            print(f"  ! Check hardware setup and calibration")
    
    print()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n[STOPPED] Analysis interrupted by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n[ERROR] {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)