"""
DHT22 Response Curve Plotter
Creates temperature response graphs from test data
"""

import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
from pathlib import Path

# ============================================================================
# CONFIGURATION
# ============================================================================
CSV_FILE = 'dual_dht22_test_data.csv'
OUTPUT_DIR = 'plots'

# ============================================================================
# PLOT RESPONSE CURVES
# ============================================================================
def plot_response_curves(csv_file):
    """Generate response curve plots"""
    
    # Create output directory
    Path(OUTPUT_DIR).mkdir(exist_ok=True)
    
    # Read data
    print(f"Reading data from {csv_file}...")
    df = pd.read_csv(csv_file)
    
    # Filter only data rows
    df_data = df[df['reading_count'].notna()].copy()
    
    if len(df_data) == 0:
        print("No data found in CSV!")
        return
    
    print(f"Found {len(df_data)} data points")
    
    # Convert elapsed time to seconds
    df_data['elapsed_s'] = df_data['elapsed_ms'] / 1000.0
    
    # Get target temperature
    target_temp = df_data['target_temp_C'].iloc[0]
    
    # ========================================================================
    # PLOT 1: Both sensors on same graph
    # ========================================================================
    plt.figure(figsize=(12, 7))
    
    # Plot inside sensor
    plt.plot(df_data['elapsed_s'], df_data['temp_inside_C'], 
             'b-', linewidth=2, label='Inside Sensor', alpha=0.8)
    
    # Plot outside sensor
    plt.plot(df_data['elapsed_s'], df_data['temp_outside_C'], 
             'r-', linewidth=2, label='Outside Sensor', alpha=0.8)
    
    # Target temperature line
    plt.axhline(y=target_temp, color='g', linestyle='--', 
                linewidth=2, label=f'Target: {target_temp}°C')
    
    # Tolerance bounds
    plt.axhline(y=target_temp + 0.2, color='g', linestyle=':', 
                linewidth=1, alpha=0.5, label='±0.2°C Tolerance')
    plt.axhline(y=target_temp - 0.2, color='g', linestyle=':', 
                linewidth=1, alpha=0.5)
    
    # Mark when targets were reached
    inside_reached = df_data[df_data['inside_reached'] == 1]
    outside_reached = df_data[df_data['outside_reached'] == 1]
    
    if len(inside_reached) > 0:
        first_inside = inside_reached.iloc[0]
        plt.axvline(x=first_inside['elapsed_s'], color='b', 
                   linestyle=':', alpha=0.5)
        plt.text(first_inside['elapsed_s'], plt.ylim()[1]*0.95, 
                f"Inside: {first_inside['elapsed_s']:.1f}s", 
                rotation=90, verticalalignment='top', color='blue')
    
    if len(outside_reached) > 0:
        first_outside = outside_reached.iloc[0]
        plt.axvline(x=first_outside['elapsed_s'], color='r', 
                   linestyle=':', alpha=0.5)
        plt.text(first_outside['elapsed_s'], plt.ylim()[1]*0.95, 
                f"Outside: {first_outside['elapsed_s']:.1f}s", 
                rotation=90, verticalalignment='top', color='red')
    
    plt.xlabel('Time (seconds)', fontsize=12, fontweight='bold')
    plt.ylabel('Temperature (°C)', fontsize=12, fontweight='bold')
    plt.title('DHT22 Temperature Response Curves', fontsize=14, fontweight='bold')
    plt.legend(loc='best', fontsize=10)
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    
    output_file = Path(OUTPUT_DIR) / 'response_curves_combined.png'
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f"✓ Saved: {output_file}")
    
    # ========================================================================
    # PLOT 2: Separate subplots for each sensor
    # ========================================================================
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 10), sharex=True)
    
    # Inside sensor subplot
    ax1.plot(df_data['elapsed_s'], df_data['temp_inside_C'], 
             'b-', linewidth=2, label='Inside Sensor')
    ax1.axhline(y=target_temp, color='g', linestyle='--', 
                linewidth=2, label=f'Target: {target_temp}°C')
    ax1.axhline(y=target_temp + 0.2, color='g', linestyle=':', 
                linewidth=1, alpha=0.5)
    ax1.axhline(y=target_temp - 0.2, color='g', linestyle=':', 
                linewidth=1, alpha=0.5)
    
    if len(inside_reached) > 0:
        first_inside = inside_reached.iloc[0]
        ax1.axvline(x=first_inside['elapsed_s'], color='b', 
                   linestyle=':', alpha=0.5)
        ax1.text(first_inside['elapsed_s'], ax1.get_ylim()[1]*0.95, 
                f"{first_inside['elapsed_s']:.1f}s", 
                rotation=90, verticalalignment='top', color='blue')
    
    ax1.set_ylabel('Temperature (°C)', fontsize=11, fontweight='bold')
    ax1.set_title('Inside Sensor Response', fontsize=12, fontweight='bold')
    ax1.legend(loc='best')
    ax1.grid(True, alpha=0.3)
    
    # Outside sensor subplot
    ax2.plot(df_data['elapsed_s'], df_data['temp_outside_C'], 
             'r-', linewidth=2, label='Outside Sensor')
    ax2.axhline(y=target_temp, color='g', linestyle='--', 
                linewidth=2, label=f'Target: {target_temp}°C')
    ax2.axhline(y=target_temp + 0.2, color='g', linestyle=':', 
                linewidth=1, alpha=0.5)
    ax2.axhline(y=target_temp - 0.2, color='g', linestyle=':', 
                linewidth=1, alpha=0.5)
    
    if len(outside_reached) > 0:
        first_outside = outside_reached.iloc[0]
        ax2.axvline(x=first_outside['elapsed_s'], color='r', 
                   linestyle=':', alpha=0.5)
        ax2.text(first_outside['elapsed_s'], ax2.get_ylim()[1]*0.95, 
                f"{first_outside['elapsed_s']:.1f}s", 
                rotation=90, verticalalignment='top', color='red')
    
    ax2.set_xlabel('Time (seconds)', fontsize=11, fontweight='bold')
    ax2.set_ylabel('Temperature (°C)', fontsize=11, fontweight='bold')
    ax2.set_title('Outside Sensor Response', fontsize=12, fontweight='bold')
    ax2.legend(loc='best')
    ax2.grid(True, alpha=0.3)
    
    plt.tight_layout()
    
    output_file = Path(OUTPUT_DIR) / 'response_curves_separate.png'
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f"✓ Saved: {output_file}")
    
    # ========================================================================
    # PLOT 3: Temperature difference between sensors over time
    # ========================================================================
    plt.figure(figsize=(12, 6))
    
    df_data['temp_diff'] = abs(df_data['temp_inside_C'] - df_data['temp_outside_C'])
    
    plt.plot(df_data['elapsed_s'], df_data['temp_diff'], 
             'purple', linewidth=2, label='|Inside - Outside|')
    plt.axhline(y=df_data['temp_diff'].mean(), color='orange', 
                linestyle='--', linewidth=2, 
                label=f'Mean Difference: {df_data["temp_diff"].mean():.2f}°C')
    
    plt.xlabel('Time (seconds)', fontsize=12, fontweight='bold')
    plt.ylabel('Temperature Difference (°C)', fontsize=12, fontweight='bold')
    plt.title('Inter-Sensor Temperature Difference', fontsize=14, fontweight='bold')
    plt.legend(loc='best', fontsize=10)
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    
    output_file = Path(OUTPUT_DIR) / 'sensor_difference.png'
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f"✓ Saved: {output_file}")
    
    # ========================================================================
    # PLOT 4: Accuracy comparison (error from target)
    # ========================================================================
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))
    
    # Calculate errors
    df_data['inside_error'] = df_data['temp_inside_C'] - target_temp
    df_data['outside_error'] = df_data['temp_outside_C'] - target_temp
    
    # Inside sensor error
    ax1.plot(df_data['elapsed_s'], df_data['inside_error'], 
             'b-', linewidth=2, alpha=0.7)
    ax1.axhline(y=0, color='g', linestyle='--', linewidth=2, label='Perfect Accuracy')
    ax1.axhline(y=0.2, color='gray', linestyle=':', alpha=0.5)
    ax1.axhline(y=-0.2, color='gray', linestyle=':', alpha=0.5)
    ax1.fill_between(df_data['elapsed_s'], -0.2, 0.2, alpha=0.2, color='green', 
                     label='±0.2°C Tolerance')
    ax1.set_xlabel('Time (seconds)', fontsize=11, fontweight='bold')
    ax1.set_ylabel('Error (°C)', fontsize=11, fontweight='bold')
    ax1.set_title('Inside Sensor Accuracy', fontsize=12, fontweight='bold')
    ax1.legend(loc='best')
    ax1.grid(True, alpha=0.3)
    
    # Outside sensor error
    ax2.plot(df_data['elapsed_s'], df_data['outside_error'], 
             'r-', linewidth=2, alpha=0.7)
    ax2.axhline(y=0, color='g', linestyle='--', linewidth=2, label='Perfect Accuracy')
    ax2.axhline(y=0.2, color='gray', linestyle=':', alpha=0.5)
    ax2.axhline(y=-0.2, color='gray', linestyle=':', alpha=0.5)
    ax2.fill_between(df_data['elapsed_s'], -0.2, 0.2, alpha=0.2, color='green', 
                     label='±0.2°C Tolerance')
    ax2.set_xlabel('Time (seconds)', fontsize=11, fontweight='bold')
    ax2.set_ylabel('Error (°C)', fontsize=11, fontweight='bold')
    ax2.set_title('Outside Sensor Accuracy', fontsize=12, fontweight='bold')
    ax2.legend(loc='best')
    ax2.grid(True, alpha=0.3)
    
    plt.tight_layout()
    
    output_file = Path(OUTPUT_DIR) / 'accuracy_comparison.png'
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f"✓ Saved: {output_file}")
    
    # ========================================================================
    # Print statistics
    # ========================================================================
    print("\n" + "="*70)
    print("ANALYSIS COMPLETE")
    print("="*70)
    print(f"Target temperature: {target_temp}°C")
    print(f"\nInside Sensor:")
    print(f"  Mean error: {df_data['inside_error'].mean():.3f}°C")
    print(f"  Std dev error: {df_data['inside_error'].std():.3f}°C")
    if len(inside_reached) > 0:
        print(f"  Response time: {inside_reached.iloc[0]['elapsed_s']:.2f}s")
    
    print(f"\nOutside Sensor:")
    print(f"  Mean error: {df_data['outside_error'].mean():.3f}°C")
    print(f"  Std dev error: {df_data['outside_error'].std():.3f}°C")
    if len(outside_reached) > 0:
        print(f"  Response time: {outside_reached.iloc[0]['elapsed_s']:.2f}s")
    
    print(f"\nInter-sensor difference:")
    print(f"  Mean: {df_data['temp_diff'].mean():.3f}°C")
    print(f"  Max: {df_data['temp_diff'].max():.3f}°C")
    print("="*70)
    
    plt.show()

# ============================================================================
# MAIN
# ============================================================================
def main():
    print("=" * 70)
    print("DHT22 Response Curve Plotter")
    print("=" * 70)
    print()
    
    csv_path = Path(CSV_FILE)
    if not csv_path.exists():
        print(f"Error: CSV file not found: {CSV_FILE}")
        print("Please make sure the file exists in the current directory.")
        return
    
    plot_response_curves(CSV_FILE)
    
    print(f"\n✓ All plots saved to '{OUTPUT_DIR}/' directory")

if __name__ == "__main__":
    main()