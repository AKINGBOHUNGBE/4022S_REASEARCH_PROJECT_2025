import numpy as np
import matplotlib.pyplot as plt
import serial
import time
from collections import deque
from scipy import signal

# ============================================================================
# CONFIGURATION - Match your firmware values
# ============================================================================
CALIB_SLOPE_3PT = 0.03919674
CALIB_OFFSET_3PT = 128726.51

SAMPLES_PER_READING = 20
MOVING_AVG_SIZE = 10
NOISE_FILTER_THRESHOLD = 1.0
HYSTERESIS_COMPENSATION = 0.98

# Serial port configuration
SERIAL_PORT = 'COM5'  # Change to your port (e.g., '/dev/ttyUSB0' on Linux)
BAUD_RATE = 115200
TEST_DURATION = 60  # seconds

# ============================================================================
# FILTERING FUNCTIONS (match firmware implementation)
# ============================================================================

def adc_to_weight(raw_adc):
    """Convert raw ADC to weight in grams"""
    return CALIB_SLOPE_3PT * (raw_adc - CALIB_OFFSET_3PT)

def median_filter(readings):
    """Apply median filter to remove outliers"""
    return np.median(readings)

def moving_average_filter(data, window_size=MOVING_AVG_SIZE):
    """Apply moving average filter"""
    if len(data) < window_size:
        return np.mean(data)
    return np.convolve(data, np.ones(window_size)/window_size, mode='valid')

def apply_noise_threshold(current, previous, threshold=NOISE_FILTER_THRESHOLD):
    """Ignore changes smaller than threshold"""
    if abs(current - previous) < threshold:
        return previous
    return current

# ============================================================================
# DATA COLLECTION
# ============================================================================

def collect_data_from_serial(duration=TEST_DURATION):
    """
    Collect raw ADC readings from serial port
    """
    print(f"Connecting to {SERIAL_PORT}...")
    
    try:
        ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=1)
        time.sleep(2)  # Wait for connection
        
        # Clear buffer - discard startup messages
        print("Clearing serial buffer...")
        ser.reset_input_buffer()
        time.sleep(0.5)
        
        # Discard initial responses (help menu, etc.)
        for _ in range(10):
            ser.readline()
        
        print("Collecting data... Press Ctrl+C to stop early")
        print("(Data collection may take a moment to start...)")
        
        raw_adc_data = []
        timestamps = []
        start_time = time.time()
        failed_reads = 0
        max_failed_reads = 100
        
        while (time.time() - start_time) < duration:
            try:
                ser.write(b'd')  # Request data
                time.sleep(0.01)  # Small delay for firmware to respond
                
                line = ser.readline().decode('utf-8', errors='ignore').strip()
                
                # Debug: show what we're receiving (first few times)
                if len(raw_adc_data) < 5:
                    print(f"  Received: '{line}'")
                
                # Try to extract number from line (handles both "123456" and "ADC: 123456" formats)
                if line:
                    # Remove common prefixes/suffixes
                    line = line.replace('ADC:', '').replace('[', '').replace(']', '').strip()
                    
                    # Try to convert to integer
                    try:
                        # Handle negative numbers too
                        raw_adc = int(line)
                        
                        # Sanity check (HX711 24-bit range: -8388608 to 8388607)
                        if -8388608 <= raw_adc <= 8388607:
                            raw_adc_data.append(raw_adc)
                            timestamps.append(time.time() - start_time)
                            failed_reads = 0  # Reset counter on success
                            
                            if len(raw_adc_data) % 50 == 0:
                                print(f"✓ Collected {len(raw_adc_data)} samples...")
                        else:
                            print(f"  Value out of range: {raw_adc}")
                    except ValueError:
                        # Not a number, skip it
                        failed_reads += 1
                        if failed_reads >= max_failed_reads:
                            print(f"\n[WARNING] {failed_reads} consecutive failed reads.")
                            print("Check that firmware is responding to 'd' command.")
                            break
                
            except Exception as e:
                print(f"Read error: {e}")
                failed_reads += 1
                if failed_reads >= max_failed_reads:
                    break
            
            time.sleep(0.05)
        
        ser.close()
        
        if len(raw_adc_data) == 0:
            print("\n[ERROR] No data collected from serial port!")
            print("Troubleshooting:")
            print("  1. Check COM port is correct")
            print("  2. Verify firmware is running (open Serial Monitor)")
            print("  3. Press 'd' manually - should see a number")
            print("  4. Check baud rate is 115200")
            print("\nUsing simulated data instead...")
            return generate_simulated_data(duration)
        
        return np.array(raw_adc_data), np.array(timestamps)
        
    except serial.SerialException as e:
        print(f"\n[ERROR] Serial port error: {e}")
        print("Using simulated data instead...")
        return generate_simulated_data(duration)

def generate_simulated_data(duration=TEST_DURATION, sample_rate=20):
    """
    Generate realistic simulated ADC data for testing
    Includes: baseline drift, noise, and step changes
    """
    num_samples = int(duration * sample_rate)
    timestamps = np.linspace(0, duration, num_samples)
    
    # Base signal (simulated stable weight around 5kg)
    base_adc = CALIB_OFFSET_3PT + (5000 / CALIB_SLOPE_3PT)
    
    # Add components:
    # 1. White noise (±50 counts typical for HX711)
    noise = np.random.normal(0, 30, num_samples)
    
    # 2. Low frequency drift (temperature, creep)
    drift = 20 * np.sin(2 * np.pi * timestamps / 30)
    
    # 3. Outliers (vibration, EMI spikes)
    outliers = np.zeros(num_samples)
    outlier_indices = np.random.choice(num_samples, size=int(num_samples * 0.02), replace=False)
    outliers[outlier_indices] = np.random.normal(0, 150, len(outlier_indices))
    
    # 4. Step changes (simulated weight additions)
    steps = np.zeros(num_samples)
    if num_samples > 400:
        steps[200:400] = 500 / CALIB_SLOPE_3PT  # +500g weight added
        steps[600:800] = -300 / CALIB_SLOPE_3PT  # -300g removed
    
    raw_adc = base_adc + noise + drift + outliers + steps
    
    return raw_adc.astype(int), timestamps

# ============================================================================
# FILTER PIPELINE
# ============================================================================

def process_unfiltered(raw_adc_data):
    """Convert raw ADC directly to weight (no filtering)"""
    return adc_to_weight(raw_adc_data)

def process_with_median_only(raw_adc_data, window=SAMPLES_PER_READING):
    """Apply only median filter"""
    filtered = []
    for i in range(len(raw_adc_data)):
        start = max(0, i - window + 1)
        chunk = raw_adc_data[start:i+1]
        filtered.append(adc_to_weight(median_filter(chunk)))
    return np.array(filtered)

def process_with_full_pipeline(raw_adc_data):
    """Apply full filter chain from firmware"""
    # Step 1: Group into reading windows and apply median
    median_filtered = []
    for i in range(0, len(raw_adc_data), SAMPLES_PER_READING):
        chunk = raw_adc_data[i:i+SAMPLES_PER_READING]
        if len(chunk) >= SAMPLES_PER_READING // 2:
            median_filtered.append(median_filter(chunk))
    
    # Step 2: Convert to weight
    weights = adc_to_weight(np.array(median_filtered))
    
    # Step 3: Apply hysteresis compensation
    weights *= HYSTERESIS_COMPENSATION
    
    # Step 4: Apply moving average
    if len(weights) < MOVING_AVG_SIZE:
        smoothed = weights
    else:
        smoothed = moving_average_filter(weights, MOVING_AVG_SIZE)
        # Pad to match original length
        pad_size = len(weights) - len(smoothed)
        smoothed = np.concatenate([weights[:pad_size], smoothed])
    
    # Step 5: Apply noise threshold
    thresholded = [smoothed[0]]
    for val in smoothed[1:]:
        thresholded.append(apply_noise_threshold(val, thresholded[-1]))
    
    return np.array(thresholded)

# ============================================================================
# ANALYSIS FUNCTIONS
# ============================================================================

def calculate_rms_noise(data):
    """Calculate RMS noise (detrended)"""
    # Remove linear trend
    x = np.arange(len(data))
    coeffs = np.polyfit(x, data, 1)
    trend = np.polyval(coeffs, x)
    detrended = data - trend
    
    # Calculate RMS
    rms = np.sqrt(np.mean(detrended**2))
    return rms

def calculate_peak_to_peak(data):
    """Calculate peak-to-peak variation"""
    return np.max(data) - np.min(data)

def calculate_std_deviation(data):
    """Calculate standard deviation"""
    return np.std(data)

def detect_outliers(data, threshold=3):
    """Detect outliers using z-score method"""
    z_scores = np.abs((data - np.mean(data)) / np.std(data))
    return np.sum(z_scores > threshold)

# ============================================================================
# VISUALIZATION
# ============================================================================

def plot_comparison(timestamps, raw_adc, unfiltered, median_only, full_pipeline):
    """Create comprehensive comparison plot"""
    
    fig = plt.figure(figsize=(16, 12))
    
    # 1. Time series comparison
    ax1 = plt.subplot(3, 2, 1)
    ax1.plot(timestamps, unfiltered, 'r-', alpha=0.3, linewidth=0.5, label='Unfiltered')
    ax1.plot(timestamps, median_only, 'orange', alpha=0.7, linewidth=1, label='Median Only')
    ax1.plot(timestamps, full_pipeline, 'b-', linewidth=1.5, label='Full Pipeline')
    ax1.set_xlabel('Time (s)')
    ax1.set_ylabel('Weight (g)')
    ax1.set_title('Filter Comparison: Time Series')
    ax1.legend()
    ax1.grid(True, alpha=0.3)
    
    # 2. Zoomed view (first 10 seconds)
    ax2 = plt.subplot(3, 2, 2)
    zoom_mask = timestamps < 10
    ax2.plot(timestamps[zoom_mask], unfiltered[zoom_mask], 'r-', alpha=0.5, linewidth=1, label='Unfiltered')
    ax2.plot(timestamps[zoom_mask], median_only[zoom_mask], 'orange', linewidth=1.5, label='Median Only')
    ax2.plot(timestamps[zoom_mask], full_pipeline[zoom_mask], 'b-', linewidth=2, label='Full Pipeline')
    ax2.set_xlabel('Time (s)')
    ax2.set_ylabel('Weight (g)')
    ax2.set_title('Zoomed View (0-10s)')
    ax2.legend()
    ax2.grid(True, alpha=0.3)
    
    # 3. Residuals (difference from filtered)
    ax3 = plt.subplot(3, 2, 3)
    residuals_unfiltered = unfiltered - full_pipeline
    residuals_median = median_only - full_pipeline
    ax3.plot(timestamps, residuals_unfiltered, 'r-', alpha=0.5, linewidth=0.5, label='Unfiltered - Filtered')
    ax3.plot(timestamps, residuals_median, 'orange', linewidth=1, label='Median - Filtered')
    ax3.axhline(0, color='b', linestyle='--', linewidth=2)
    ax3.set_xlabel('Time (s)')
    ax3.set_ylabel('Residual (g)')
    ax3.set_title('Filtering Residuals')
    ax3.legend()
    ax3.grid(True, alpha=0.3)
    
    # 4. Histogram of residuals
    ax4 = plt.subplot(3, 2, 4)
    ax4.hist(residuals_unfiltered, bins=50, alpha=0.5, color='red', label='Unfiltered', edgecolor='black')
    ax4.hist(residuals_median, bins=50, alpha=0.5, color='orange', label='Median Only', edgecolor='black')
    ax4.axvline(0, color='blue', linestyle='--', linewidth=2)
    ax4.set_xlabel('Residual (g)')
    ax4.set_ylabel('Frequency')
    ax4.set_title('Residual Distribution')
    ax4.legend()
    ax4.grid(True, alpha=0.3, axis='y')
    
    # 5. Power Spectral Density
    ax5 = plt.subplot(3, 2, 5)
    
    # Calculate PSD
    fs = 1 / np.mean(np.diff(timestamps))  # Sampling frequency
    f_unfiltered, psd_unfiltered = signal.welch(unfiltered, fs, nperseg=min(256, len(unfiltered)//2))
    f_median, psd_median = signal.welch(median_only, fs, nperseg=min(256, len(median_only)//2))
    f_filtered, psd_filtered = signal.welch(full_pipeline, fs, nperseg=min(256, len(full_pipeline)//2))
    
    ax5.semilogy(f_unfiltered, psd_unfiltered, 'r-', alpha=0.7, label='Unfiltered')
    ax5.semilogy(f_median, psd_median, 'orange', linewidth=1.5, label='Median Only')
    ax5.semilogy(f_filtered, psd_filtered, 'b-', linewidth=2, label='Full Pipeline')
    ax5.set_xlabel('Frequency (Hz)')
    ax5.set_ylabel('PSD (g²/Hz)')
    ax5.set_title('Power Spectral Density')
    ax5.legend()
    ax5.grid(True, alpha=0.3, which='both')
    
    # 6. Performance metrics table
    ax6 = plt.subplot(3, 2, 6)
    ax6.axis('off')
    
    # Calculate metrics
    metrics = [
        ['Metric', 'Unfiltered', 'Median Only', 'Full Pipeline'],
        ['RMS Noise (g)', f'{calculate_rms_noise(unfiltered):.2f}', 
         f'{calculate_rms_noise(median_only):.2f}', 
         f'{calculate_rms_noise(full_pipeline):.2f}'],
        ['Peak-to-Peak (g)', f'{calculate_peak_to_peak(unfiltered):.2f}', 
         f'{calculate_peak_to_peak(median_only):.2f}', 
         f'{calculate_peak_to_peak(full_pipeline):.2f}'],
        ['Std Dev (g)', f'{calculate_std_deviation(unfiltered):.2f}', 
         f'{calculate_std_deviation(median_only):.2f}', 
         f'{calculate_std_deviation(full_pipeline):.2f}'],
        ['Outliers (3σ)', f'{detect_outliers(unfiltered)}', 
         f'{detect_outliers(median_only)}', 
         f'{detect_outliers(full_pipeline)}']
    ]
    
    table = ax6.table(cellText=metrics, cellLoc='center', loc='center',
                      colWidths=[0.3, 0.23, 0.23, 0.24])
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1, 2)
    
    # Style header row
    for i in range(4):
        table[(0, i)].set_facecolor('#4CAF50')
        table[(0, i)].set_text_props(weight='bold', color='white')
    
    # Highlight best values in each row
    for row in range(1, 5):
        values = [float(metrics[row][i]) for i in range(1, 4)]
        best_idx = np.argmin(values) + 1
        table[(row, best_idx)].set_facecolor('#90EE90')
    
    ax6.set_title('Performance Metrics Comparison', fontsize=12, fontweight='bold', pad=20)
    
    plt.tight_layout()
    plt.savefig('filter_comparison.png', dpi=300, bbox_inches='tight')
    print("\n✓ Plot saved: filter_comparison.png")
    
    return fig

# ============================================================================
# MAIN EXECUTION
# ============================================================================

def main():
    print("="*70)
    print("  LOAD CELL FILTER PERFORMANCE ANALYSIS")
    print("="*70)
    
    # Collect data
    print("\n1. Collecting data...")
    print("   Options:")
    print("   - Connect serial port for real data")
    print("   - Or use simulated data for testing\n")
    
    use_serial = input("Use serial port? (y/n): ").lower() == 'y'
    
    if use_serial:
        raw_adc, timestamps = collect_data_from_serial()
    else:
        print("\nGenerating simulated data...")
        raw_adc, timestamps = generate_simulated_data()
    
    print(f"Collected {len(raw_adc)} samples over {timestamps[-1]:.1f}s")
    
    # Process with different filter configurations
    print("\n2. Processing data...")
    unfiltered = process_unfiltered(raw_adc)
    median_only = process_with_median_only(raw_adc)
    full_pipeline = process_with_full_pipeline(raw_adc)
    
    # Ensure all arrays are same length for comparison
    min_len = min(len(unfiltered), len(median_only), len(full_pipeline))
    unfiltered = unfiltered[:min_len]
    median_only = median_only[:min_len]
    full_pipeline = full_pipeline[:min_len]
    timestamps = timestamps[:min_len]
    
    # Calculate residual errors (deviation from mean)
    mean_weight = np.mean(full_pipeline)
    
    residual_unfiltered = np.abs(unfiltered - mean_weight)
    residual_median = np.abs(median_only - mean_weight)
    residual_filtered = np.abs(full_pipeline - mean_weight)
    
    # Print simplified summary
    print("\n" + "="*70)
    print("  FILTER PERFORMANCE SUMMARY")
    print("="*70)
    
    print(f"\nMean Weight: {mean_weight:.1f} g")
    print(f"Samples:     {len(unfiltered)}")
    print(f"Duration:    {timestamps[-1]:.1f} s")
    
    print("\n" + "-"*70)
    print("BEFORE FILTERING (Raw ADC → Weight)")
    print("-"*70)
    print(f"  Mean Residual Error:      {np.mean(residual_unfiltered):>8.2f} g")
    print(f"  RMS Noise:                {calculate_rms_noise(unfiltered):>8.2f} g")
    print(f"  Standard Deviation:       {np.std(unfiltered):>8.2f} g")
    print(f"  Peak-to-Peak Variation:   {calculate_peak_to_peak(unfiltered):>8.2f} g")
    
    print("\n" + "-"*70)
    print("AFTER MEDIAN FILTER")
    print("-"*70)
    print(f"  Mean Residual Error:      {np.mean(residual_median):>8.2f} g")
    print(f"  RMS Noise:                {calculate_rms_noise(median_only):>8.2f} g")
    print(f"  Standard Deviation:       {np.std(median_only):>8.2f} g")
    print(f"  Peak-to-Peak Variation:   {calculate_peak_to_peak(median_only):>8.2f} g")
    print(f"  Improvement:              {(1 - np.mean(residual_median)/np.mean(residual_unfiltered))*100:>7.1f} %")
    
    print("\n" + "-"*70)
    print("AFTER FULL PIPELINE (Median + Moving Average)")
    print("-"*70)
    print(f"  Mean Residual Error:      {np.mean(residual_filtered):>8.2f} g")
    print(f"  RMS Noise:                {calculate_rms_noise(full_pipeline):>8.2f} g")
    print(f"  Standard Deviation:       {np.std(full_pipeline):>8.2f} g")
    print(f"  Peak-to-Peak Variation:   {calculate_peak_to_peak(full_pipeline):>8.2f} g")
    print(f"  Improvement:              {(1 - np.mean(residual_filtered)/np.mean(residual_unfiltered))*100:>7.1f} %")
    
    print("\n" + "="*70)
    print("  FILTERING EFFECTIVENESS")
    print("="*70)
    print(f"  Noise Reduction:          {(1 - calculate_rms_noise(full_pipeline)/calculate_rms_noise(unfiltered))*100:.1f} %")
    print(f"  Error Reduction:          {(1 - np.mean(residual_filtered)/np.mean(residual_unfiltered))*100:.1f} %")
    print(f"  Stability Improvement:    {(1 - np.std(full_pipeline)/np.std(unfiltered))*100:.1f} %")
    
    # Check if meets specification
    spec_limit = 50  # Target <50g noise floor
    print("\n" + "-"*70)
    if calculate_rms_noise(full_pipeline) < spec_limit:
        print(f"  PASS: RMS noise ({calculate_rms_noise(full_pipeline):.2f}g) < {spec_limit}g target")
    else:
        print(f"  FAIL: RMS noise ({calculate_rms_noise(full_pipeline):.2f}g) > {spec_limit}g target")
    print("-"*70)
    
    print("\n" + "="*70)
    
    # Generate simple plot
    print("\n3. Generating plot...")
    plot_simple_comparison(timestamps, unfiltered, median_only, full_pipeline)
    
    print("\nAnalysis complete!")
    print("="*70)
    
    plt.show()

def plot_simple_comparison(timestamps, unfiltered, median_only, full_pipeline):
    """Create simplified comparison plot"""
    
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    
    # 1. Before and After Time Series
    ax1 = axes[0, 0]
    ax1.plot(timestamps, unfiltered, 'r-', alpha=0.3, linewidth=0.5, label='Before Filtering')
    ax1.plot(timestamps, full_pipeline, 'b-', linewidth=1.5, label='After Filtering')
    ax1.set_xlabel('Time (s)', fontsize=11)
    ax1.set_ylabel('Weight (g)', fontsize=11)
    ax1.set_title('Before vs After Filtering', fontsize=12, fontweight='bold')
    ax1.legend(fontsize=10)
    ax1.grid(True, alpha=0.3)
    
    # 2. Residual Error Comparison
    ax2 = axes[0, 1]
    mean_weight = np.mean(full_pipeline)
    residuals_before = unfiltered - mean_weight
    residuals_after = full_pipeline - mean_weight
    
    ax2.plot(timestamps, residuals_before, 'r-', alpha=0.3, linewidth=0.5, label='Before')
    ax2.plot(timestamps, residuals_after, 'b-', linewidth=1.5, label='After')
    ax2.axhline(0, color='black', linestyle='--', linewidth=1)
    ax2.set_xlabel('Time (s)', fontsize=11)
    ax2.set_ylabel('Residual Error (g)', fontsize=11)
    ax2.set_title('Residual Error from Mean', fontsize=12, fontweight='bold')
    ax2.legend(fontsize=10)
    ax2.grid(True, alpha=0.3)
    
    # 3. Moving Average Effect
    ax3 = axes[1, 0]
    ax3.plot(timestamps, median_only, 'orange', linewidth=1, label='Median Only')
    ax3.plot(timestamps, full_pipeline, 'b-', linewidth=1.5, label='+ Moving Average')
    ax3.set_xlabel('Time (s)', fontsize=11)
    ax3.set_ylabel('Weight (g)', fontsize=11)
    ax3.set_title('Moving Average Smoothing', fontsize=12, fontweight='bold')
    ax3.legend(fontsize=10)
    ax3.grid(True, alpha=0.3)
    
    # 4. Performance Summary Table
    ax4 = axes[1, 1]
    ax4.axis('off')
    
    rms_before = calculate_rms_noise(unfiltered)
    rms_after = calculate_rms_noise(full_pipeline)
    improvement = (1 - rms_after/rms_before) * 100
    
    summary_text = f"""
FILTER PERFORMANCE

Before Filtering:
  RMS Noise:     {rms_before:.2f} g
  Std Dev:       {np.std(unfiltered):.2f} g
  Peak-to-Peak:  {calculate_peak_to_peak(unfiltered):.2f} g

After Filtering:
  RMS Noise:     {rms_after:.2f} g
  Std Dev:       {np.std(full_pipeline):.2f} g
  Peak-to-Peak:  {calculate_peak_to_peak(full_pipeline):.2f} g

Improvement:     {improvement:.1f}%

Specification:   <50g RMS
Status:          {"PASS" if rms_after < 50 else "FAIL"}
"""
    
    ax4.text(0.1, 0.5, summary_text, fontsize=11, family='monospace',
             verticalalignment='center',
             bbox=dict(boxstyle='round', facecolor='lightblue', alpha=0.3))
    ax4.set_title('Performance Summary', fontsize=12, fontweight='bold')
    
    plt.suptitle('Load Cell Filter Analysis', fontsize=14, fontweight='bold')
    plt.tight_layout()
    plt.savefig('filter_analysis_simple.png', dpi=300, bbox_inches='tight')
    print("Plot saved: filter_analysis_simple.png")

if __name__ == "__main__":
    main()