"""
Positional Accuracy Analyzer - Enhanced Version
Analyzes 9-position test data with gradient heatmap
Green (<150g error) to Red (>150g error)
"""

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
import sys
import os

# ============================================================================
# CONFIGURATION
# ============================================================================

ACCURACY_THRESHOLD = 150  # Green if error < 150g, Red if > 150g

POSITION_LABELS = {
    'CORNER_NW': 'NW',
    'EDGE_N': 'N',
    'CORNER_NE': 'NE',
    'EDGE_W': 'W',
    'CENTER': 'C',
    'EDGE_E': 'E',
    'CORNER_SW': 'SW',
    'EDGE_S': 'S',
    'CORNER_SE': 'SE'
}

# ============================================================================
# DATA LOADING
# ============================================================================

def load_data(filename):
    """Load positional accuracy data"""
    print(f"Loading data from {filename}...")
    
    if not os.path.exists(filename):
        print(f"[ERROR] File not found: {filename}")
        sys.exit(1)
    
    df = pd.read_csv(filename)
    
    print(f"  Loaded {len(df)} samples")
    print(f"  Positions: {df['position'].nunique()}")
    print(f"  Weights tested: {sorted(df['known_weight_g'].unique())}")
    print()
    
    return df

# ============================================================================
# ANALYSIS FUNCTIONS
# ============================================================================

def calculate_position_statistics(df):
    """Calculate statistics for each position"""
    
    stats = []
    
    for (weight, position), group in df.groupby(['known_weight_g', 'position']):
        measured = group['measured_weight_g'].values
        errors = group['error_g'].values
        
        stats.append({
            'known_weight': weight,
            'position': position,
            'position_label': POSITION_LABELS.get(position, position),
            'grid_row': group['grid_row'].iloc[0],
            'grid_col': group['grid_col'].iloc[0],
            'mean_measured': np.mean(measured),
            'std_measured': np.std(measured),
            'mean_error': np.mean(errors),
            'abs_mean_error': np.abs(np.mean(errors)),
            'std_error': np.std(errors),
            'max_error': np.max(np.abs(errors)),
            'samples': len(measured)
        })
    
    return pd.DataFrame(stats)

def print_statistics(stats_df):
    """Print position comparison statistics"""
    
    print("\n" + "=" * 100)
    print("POSITIONAL ACCURACY ANALYSIS")
    print("=" * 100)
    
    for weight in sorted(stats_df['known_weight'].unique()):
        weight_stats = stats_df[stats_df['known_weight'] == weight]
        
        print(f"\n{'─' * 100}")
        print(f"WEIGHT: {weight}g")
        print('─' * 100)
        print(f"{'Position':<20} {'Mean Reading':<15} {'Error':<15} {'Abs Error':<15} {'Max Error':<15} {'Status':<10}")
        print('─' * 100)
        
        for _, row in weight_stats.iterrows():
            status = "✓ GOOD" if row['abs_mean_error'] < ACCURACY_THRESHOLD else "✗ POOR"
            print(f"{row['position_label']:<20} "
                  f"{row['mean_measured']:>10.2f}g    "
                  f"{row['mean_error']:>+8.2f}g      "
                  f"{row['abs_mean_error']:>8.2f}g      "
                  f"{row['max_error']:>8.2f}g      "
                  f"{status}")
        
        # Find best and worst positions
        best_pos = weight_stats.loc[weight_stats['abs_mean_error'].idxmin()]
        worst_pos = weight_stats.loc[weight_stats['abs_mean_error'].idxmax()]
        
        print('─' * 100)
        print(f"Best position:  {best_pos['position_label']} (error: {best_pos['mean_error']:+.2f}g)")
        print(f"Worst position: {worst_pos['position_label']} (error: {worst_pos['mean_error']:+.2f}g)")
        
        # Position variation
        max_variation = weight_stats['mean_measured'].max() - weight_stats['mean_measured'].min()
        print(f"Position variation: {max_variation:.2f}g ({(max_variation/weight*100):.1f}%)")
        
        # Count positions within spec
        good_positions = len(weight_stats[weight_stats['abs_mean_error'] < ACCURACY_THRESHOLD])
        print(f"Positions within ±{ACCURACY_THRESHOLD}g: {good_positions}/{len(weight_stats)}")
    
    print("=" * 100)

# ============================================================================
# PLOTTING FUNCTIONS
# ============================================================================

def plot_gradient_heatmap(stats_df):
    """Create gradient heatmap: Green (<150g) to Red (>150g)"""
    
    weights = sorted(stats_df['known_weight'].unique())
    
    fig, axes = plt.subplots(1, len(weights), figsize=(8 * len(weights), 7))
    
    if len(weights) == 1:
        axes = [axes]
    
    fig.suptitle('Positional Accuracy Heatmap\n(Green = Good <150g error, Red = Poor >150g error)', 
                 fontsize=16, fontweight='bold', y=0.98)
    
    # Create custom colormap: Green (0) -> Yellow (150) -> Red (300+)
    colors = ['#00C853', '#64DD17', '#FFEB3B', '#FF9800', '#FF5722', '#D32F2F']
    n_bins = 100
    cmap = LinearSegmentedColormap.from_list('accuracy', colors, N=n_bins)
    
    for idx, weight in enumerate(weights):
        ax = axes[idx]
        
        # Create 3x3 grid
        grid = np.full((3, 3), np.nan)
        
        weight_stats = stats_df[stats_df['known_weight'] == weight]
        
        for _, row in weight_stats.iterrows():
            r, c = int(row['grid_row']), int(row['grid_col'])
            grid[r, c] = row['abs_mean_error']  # Use absolute error
        
        # Plot heatmap with custom colormap
        # Limit color scale to 0-300g for better visualization
        im = ax.imshow(grid, cmap=cmap, aspect='auto', 
                      vmin=0, vmax=300, interpolation='bilinear')
        
        # Add text annotations
        for r in range(3):
            for c in range(3):
                if not np.isnan(grid[r, c]):
                    error = grid[r, c]
                    
                    # Determine text color based on background
                    text_color = 'white' if error > 150 else 'black'
                    
                    # Find position label
                    pos_label = None
                    for _, row in weight_stats.iterrows():
                        if int(row['grid_row']) == r and int(row['grid_col']) == c:
                            pos_label = row['position_label']
                            break
                    
                    # Error value (large, bold)
                    ax.text(c, r, f'{error:.0f}g', 
                           ha='center', va='center',
                           color=text_color,
                           fontsize=18, fontweight='bold')
                    
                    # Position label (small, below)
                    if pos_label:
                        ax.text(c, r + 0.35, pos_label,
                               ha='center', va='center',
                               color=text_color,
                               fontsize=10, style='italic')
        
        # Add reference lines for threshold
        ax.axhline(0.5, color='gray', linewidth=0.5, alpha=0.3)
        ax.axhline(1.5, color='gray', linewidth=0.5, alpha=0.3)
        ax.axvline(0.5, color='gray', linewidth=0.5, alpha=0.3)
        ax.axvline(1.5, color='gray', linewidth=0.5, alpha=0.3)
        
        # Labels
        ax.set_xticks([0, 1, 2])
        ax.set_yticks([0, 1, 2])
        ax.set_xticklabels(['Left', 'Center', 'Right'], fontsize=11)
        ax.set_yticklabels(['Top', 'Center', 'Bottom'], fontsize=11)
        ax.set_title(f'{weight}g Weight\nPosition Accuracy Map', 
                    fontsize=13, fontweight='bold', pad=15)
        
        # Colorbar
        cbar = plt.colorbar(im, ax=ax, label='Absolute Error (g)', fraction=0.046, pad=0.04)
        cbar.ax.axhline(ACCURACY_THRESHOLD, color='yellow', linewidth=3, linestyle='--')
        cbar.ax.text(1.5, ACCURACY_THRESHOLD, f'{ACCURACY_THRESHOLD}g\nthreshold', 
                    va='center', fontsize=9, fontweight='bold')
    
    plt.tight_layout()
    return fig

def plot_position_comparison(stats_df):
    """Create bar charts comparing positions"""
    
    weights = sorted(stats_df['known_weight'].unique())
    n_weights = len(weights)
    
    fig, axes = plt.subplots(n_weights, 3, figsize=(18, 5 * n_weights))
    
    if n_weights == 1:
        axes = axes.reshape(1, -1)
    
    fig.suptitle('Position Comparison Statistics', 
                 fontsize=16, fontweight='bold', y=0.995)
    
    for idx, weight in enumerate(weights):
        weight_stats = stats_df[stats_df['known_weight'] == weight].sort_values('position')
        
        positions = weight_stats['position_label'].values
        
        # Color bars based on error threshold
        def get_bar_color(error):
            abs_error = abs(error)
            if abs_error < ACCURACY_THRESHOLD * 0.5:  # < 75g
                return '#4CAF50'  # Green
            elif abs_error < ACCURACY_THRESHOLD:  # 75-150g
                return '#FFC107'  # Yellow
            else:  # > 150g
                return '#F44336'  # Red
        
        x_pos = range(len(positions))
        
        # Plot 1: Mean Error
        ax1 = axes[idx, 0]
        mean_errors = weight_stats['mean_error'].values
        colors = [get_bar_color(err) for err in mean_errors]
        bars = ax1.bar(x_pos, mean_errors, color=colors, alpha=0.8, edgecolor='black', linewidth=1)
        ax1.axhline(y=0, color='black', linewidth=2, linestyle='-')
        ax1.axhline(y=ACCURACY_THRESHOLD, color='red', linewidth=1.5, linestyle='--', alpha=0.5)
        ax1.axhline(y=-ACCURACY_THRESHOLD, color='red', linewidth=1.5, linestyle='--', alpha=0.5)
        ax1.set_xticks(x_pos)
        ax1.set_xticklabels(positions, rotation=45, ha='right')
        ax1.set_ylabel('Mean Error (g)', fontsize=11, fontweight='bold')
        ax1.set_title(f'{weight}g - Mean Error by Position', fontsize=12, fontweight='bold')
        ax1.grid(True, alpha=0.3, axis='y')
        
        # Add value labels
        for bar, val in zip(bars, mean_errors):
            height = bar.get_height()
            ax1.text(bar.get_x() + bar.get_width()/2., height,
                    f'{val:+.1f}g', ha='center', 
                    va='bottom' if val >= 0 else 'top', fontsize=9, fontweight='bold')
        
        # Plot 2: Absolute Error
        ax2 = axes[idx, 1]
        abs_errors = weight_stats['abs_mean_error'].values
        colors = [get_bar_color(err) for err in abs_errors]
        bars = ax2.bar(x_pos, abs_errors, color=colors, alpha=0.8, edgecolor='black', linewidth=1)
        ax2.axhline(y=ACCURACY_THRESHOLD, color='red', linewidth=2, linestyle='--', 
                   label=f'{ACCURACY_THRESHOLD}g threshold')
        ax2.set_xticks(x_pos)
        ax2.set_xticklabels(positions, rotation=45, ha='right')
        ax2.set_ylabel('Absolute Error (g)', fontsize=11, fontweight='bold')
        ax2.set_title(f'{weight}g - Absolute Error', fontsize=12, fontweight='bold')
        ax2.legend()
        ax2.grid(True, alpha=0.3, axis='y')
        
        for bar, val in zip(bars, abs_errors):
            height = bar.get_height()
            ax2.text(bar.get_x() + bar.get_width()/2., height,
                    f'{val:.1f}g', ha='center', va='bottom', fontsize=9, fontweight='bold')
        
        # Plot 3: Max Error
        ax3 = axes[idx, 2]
        max_errors = weight_stats['max_error'].values
        colors = [get_bar_color(err) for err in max_errors]
        bars = ax3.bar(x_pos, max_errors, color=colors, alpha=0.8, edgecolor='black', linewidth=1)
        ax3.axhline(y=ACCURACY_THRESHOLD, color='red', linewidth=2, linestyle='--')
        ax3.set_xticks(x_pos)
        ax3.set_xticklabels(positions, rotation=45, ha='right')
        ax3.set_ylabel('Max Error (g)', fontsize=11, fontweight='bold')
        ax3.set_title(f'{weight}g - Maximum Error', fontsize=12, fontweight='bold')
        ax3.grid(True, alpha=0.3, axis='y')
        
        for bar, val in zip(bars, max_errors):
            height = bar.get_height()
            ax3.text(bar.get_x() + bar.get_width()/2., height,
                    f'{val:.1f}g', ha='center', va='bottom', fontsize=9, fontweight='bold')
    
    plt.tight_layout()
    return fig

def plot_3d_surface(stats_df):
    """Create 3D surface plot of errors"""
    from mpl_toolkits.mplot3d import Axes3D
    
    weights = sorted(stats_df['known_weight'].unique())
    
    fig = plt.figure(figsize=(14, 6 * len(weights)))
    
    for idx, weight in enumerate(weights):
        ax = fig.add_subplot(len(weights), 1, idx + 1, projection='3d')
        
        weight_stats = stats_df[stats_df['known_weight'] == weight]
        
        # Create meshgrid
        x = np.array([0, 1, 2])
        y = np.array([0, 1, 2])
        X, Y = np.meshgrid(x, y)
        
        # Fill Z values
        Z = np.zeros((3, 3))
        for _, row in weight_stats.iterrows():
            r, c = int(row['grid_row']), int(row['grid_col'])
            Z[r, c] = row['abs_mean_error']
        
        # Plot surface
        surf = ax.plot_surface(X, Y, Z, cmap='RdYlGn_r', 
                              vmin=0, vmax=300,
                              alpha=0.8, edgecolor='black', linewidth=0.5)
        
        # Add threshold plane
        threshold_Z = np.full((3, 3), ACCURACY_THRESHOLD)
        ax.plot_surface(X, Y, threshold_Z, alpha=0.3, color='red')
        
        ax.set_xlabel('Column (Left → Right)', fontsize=11)
        ax.set_ylabel('Row (Top → Bottom)', fontsize=11)
        ax.set_zlabel('Absolute Error (g)', fontsize=11)
        ax.set_title(f'{weight}g - 3D Error Surface', fontsize=13, fontweight='bold')
        
        # Set ticks
        ax.set_xticks([0, 1, 2])
        ax.set_yticks([0, 1, 2])
        ax.set_xticklabels(['Left', 'Center', 'Right'])
        ax.set_yticklabels(['Top', 'Center', 'Bottom'])
        
        fig.colorbar(surf, ax=ax, shrink=0.5, aspect=5)
    
    plt.tight_layout()
    return fig

# ============================================================================
# MAIN
# ============================================================================

def main():
    if len(sys.argv) < 2:
        print("Usage: python analyze_positional_accuracy.py <csv_file>")
        print("\nExample:")
        print("  python analyze_positional_accuracy.py positional_accuracy_20250107_143022.csv")
        sys.exit(1)
    
    csv_file = sys.argv[1]
    
    print("\n" + "=" * 100)
    print("  POSITIONAL ACCURACY ANALYZER - ENHANCED")
    print("=" * 100)
    print()
    
    # Load data
    df = load_data(csv_file)
    
    # Calculate statistics
    stats_df = calculate_position_statistics(df)
    
    # Print statistics
    print_statistics(stats_df)
    
    # Generate plots
    print("\nGenerating plots...")
    
    fig1 = plot_gradient_heatmap(stats_df)
    output1 = csv_file.replace('.csv', '_gradient_heatmap.png')
    fig1.savefig(output1, dpi=200, bbox_inches='tight')
    print(f"  Saved: {output1}")
    
    fig2 = plot_position_comparison(stats_df)
    output2 = csv_file.replace('.csv', '_position_comparison.png')
    fig2.savefig(output2, dpi=200, bbox_inches='tight')
    print(f"  Saved: {output2}")
    
    fig3 = plot_3d_surface(stats_df)
    output3 = csv_file.replace('.csv', '_3d_surface.png')
    fig3.savefig(output3, dpi=200, bbox_inches='tight')
    print(f"  Saved: {output3}")
    
    # Show plots
    plt.show()
    
    # Recommendations
    print("\n" + "=" * 100)
    print("RECOMMENDATIONS")
    print("=" * 100)
    
    for weight in sorted(stats_df['known_weight'].unique()):
        weight_stats = stats_df[stats_df['known_weight'] == weight]
        max_variation = weight_stats['mean_measured'].max() - weight_stats['mean_measured'].min()
        good_positions = len(weight_stats[weight_stats['abs_mean_error'] < ACCURACY_THRESHOLD])
        
        print(f"\nFor {weight}g weight:")
        print(f"  Position variation: {max_variation:.2f}g ({(max_variation/weight*100):.1f}%)")
        print(f"  Positions within ±{ACCURACY_THRESHOLD}g spec: {good_positions}/9")
        
        if good_positions == 9:
            print("  ✓ EXCELLENT - All positions meet specification!")
        elif good_positions >= 7:
            print("  ✓ GOOD - Most positions meet specification")
        elif good_positions >= 5:
            print("  ⚠ ACCEPTABLE - Majority positions meet specification")
        elif good_positions >= 3:
            print("  ⚠ FAIR - Some positions meet specification")
            print("  → Consider mechanical improvements")
        else:
            print("  ✗ POOR - Most positions fail specification")
            print("  → CRITICAL: Major mechanical issues present")
            print("  → Recommended actions:")
            print("    1. Check for binding or friction")
            print("    2. Verify load cell mounting")
            print("    3. Ensure platform is rigid and level")
            print("    4. Consider using multiple load cells")
        
        # Identify problem areas
        worst_positions = weight_stats.nlargest(3, 'abs_mean_error')
        print(f"\n  Worst performing positions:")
        for _, row in worst_positions.iterrows():
            print(f"    • {row['position_label']}: {row['mean_error']:+.1f}g error")
    
    print("\n" + "=" * 100)
    print("ANALYSIS COMPLETE")
    print("=" * 100)
    print()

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