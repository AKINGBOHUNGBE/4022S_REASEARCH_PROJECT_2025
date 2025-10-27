"""
Weight Range Accuracy Tester
Tests accuracy across a range of weights at CENTER position
"""

import serial
import time
import csv
from datetime import datetime
import sys
import os

# ============================================================================
# CONFIGURATION
# ============================================================================
SERIAL_PORT = 'COM5'  # Change to your port
BAUD_RATE = 115200

# Collection parameters
STABILIZATION_TIME = 3.0      # Wait 3 seconds for filters to stabilize
SAMPLES_PER_WEIGHT = 20       # 20 samples per weight
MIN_STABLE_READINGS = 5       # Minimum consecutive stable readings required

# ============================================================================
# SERIAL COMMUNICATION
# ============================================================================

def connect_serial(port):
    """Connect to serial port"""
    print(f"Connecting to {port}...")
    try:
        ser = serial.Serial(port, BAUD_RATE, timeout=0.5)
        time.sleep(2)
        ser.reset_input_buffer()
        print("[OK] Connected\n")
        return ser
    except Exception as e:
        print(f"[ERROR] Could not connect: {e}")
        return None

def read_weight_with_stability(ser):
    """
    Read weight and check for stability indicator
    Returns: (weight, is_stable)
    """
    if ser.in_waiting:
        try:
            line = ser.readline().decode('utf-8', errors='ignore').strip()
            
            # Look for "Weight: XXX g" format
            if "Weight:" in line:
                # Extract weight
                parts = line.split("Weight:")[1].split("g")[0].strip()
                # Remove any stability indicators
                weight_str = parts.replace("[STABLE]", "").strip()
                weight = float(weight_str)
                
                # Check if stable
                is_stable = "[STABLE]" in line
                
                # Sanity check
                if -1000 < weight < 60000:
                    return weight, is_stable
        except (ValueError, IndexError):
            pass
    
    return None, False

def wait_for_stable_reading(ser, timeout=15):
    """
    Wait for weight reading to stabilize
    Returns the stable weight or None if timeout
    """
    print("  Waiting for stabilization...", end='', flush=True)
    
    start_time = time.time()
    stable_count = 0
    last_weight = None
    
    while (time.time() - start_time) < timeout:
        weight, is_stable = read_weight_with_stability(ser)
        
        if weight is not None:
            if is_stable:
                stable_count += 1
                last_weight = weight
                
                if stable_count >= MIN_STABLE_READINGS:
                    print(f" [STABLE at {weight:.1f}g]")
                    return weight
            else:
                stable_count = 0
                last_weight = weight
                print(".", end='', flush=True)
        
        time.sleep(0.25)
    
    # Timeout - return last reading if we got any
    if last_weight is not None:
        print(f" [TIMEOUT - Using {last_weight:.1f}g]")
        return last_weight
    
    print(" [FAILED]")
    return None

def collect_samples(ser, num_samples):
    """Collect fixed number of samples"""
    samples = []
    last_weight = None
    
    print(f"  Collecting {num_samples} samples...")
    
    start_time = time.time()
    sample_count = 0
    
    while sample_count < num_samples:
        weight, is_stable = read_weight_with_stability(ser)
        
        if weight is not None:
            elapsed_ms = int((time.time() - start_time) * 1000)
            samples.append({
                'elapsed_ms': elapsed_ms,
                'weight': weight,
                'stable': is_stable
            })
            sample_count += 1
            last_weight = weight
            
            if sample_count % 5 == 0:
                print(f"    [{sample_count}/{num_samples}] {weight:.1f}g")
        
        elif last_weight is not None:
            elapsed_ms = int((time.time() - start_time) * 1000)
            samples.append({
                'elapsed_ms': elapsed_ms,
                'weight': last_weight,
                'stable': True
            })
            sample_count += 1
        
        time.sleep(0.25)
    
    total_time = time.time() - start_time
    print(f"\n  ✓ Collected {len(samples)} samples in {total_time:.1f}s")
    
    return samples

# ============================================================================
# DATA COLLECTION
# ============================================================================

def test_weight(ser, known_weight, weight_index, total_weights):
    """Test a specific weight"""
    
    print("\n" + "=" * 70)
    print(f"TESTING WEIGHT {weight_index}/{total_weights}: {known_weight}g")
    print("=" * 70)
    print()
    
    print(f"📍 Place {known_weight}g weight at CENTER of platform")
    print()
    input("Press ENTER when weight is placed...")
    
    # Wait for initial stabilization
    print()
    print(f"Waiting {STABILIZATION_TIME}s for filters to stabilize...")
    time.sleep(STABILIZATION_TIME)
    
    # Wait for stable reading
    stable_weight = wait_for_stable_reading(ser, timeout=15)
    
    if stable_weight is None:
        print("[ERROR] Could not get stable reading!")
        response = input("Skip this weight? (y/n): ")
        if response.lower() == 'y':
            return None
        else:
            sys.exit(1)
    
    # Show initial reading
    error = stable_weight - known_weight
    error_pct = (error / known_weight * 100) if known_weight > 0 else 0
    print(f"\n  Initial reading: {stable_weight:.2f}g")
    print(f"  Error: {error:+.2f}g ({error_pct:+.2f}%)")
    print()
    
    # Collect samples
    samples = collect_samples(ser, SAMPLES_PER_WEIGHT)
    
    # Calculate statistics
    weights = [s['weight'] for s in samples]
    avg_weight = sum(weights) / len(weights)
    min_weight = min(weights)
    max_weight = max(weights)
    std_dev = (sum((w - avg_weight)**2 for w in weights) / len(weights))**0.5
    avg_error = avg_weight - known_weight
    avg_error_pct = (avg_error / known_weight * 100) if known_weight > 0 else 0
    
    print()
    print(f"  Statistics:")
    print(f"    Average:  {avg_weight:.2f}g")
    print(f"    Min:      {min_weight:.2f}g")
    print(f"    Max:      {max_weight:.2f}g")
    print(f"    Range:    {max_weight - min_weight:.2f}g")
    print(f"    Std Dev:  {std_dev:.2f}g")
    print(f"    Avg Error: {avg_error:+.2f}g ({avg_error_pct:+.2f}%)")
    
    # Add metadata to samples
    for sample in samples:
        sample['known_weight'] = known_weight
        sample['error'] = sample['weight'] - known_weight
        sample['error_pct'] = (sample['error'] / known_weight * 100) if known_weight > 0 else 0
    
    return samples, avg_weight, avg_error

def collect_all_weights(ser, known_weights):
    """Collect data for all weights"""
    
    all_data = []
    summary_data = []
    
    for idx, weight in enumerate(known_weights, 1):
        result = test_weight(ser, weight, idx, len(known_weights))
        
        if result:
            samples, avg_weight, avg_error = result
            all_data.extend(samples)
            
            summary_data.append({
                'known_weight': weight,
                'avg_measured': avg_weight,
                'avg_error': avg_error,
                'error_pct': (avg_error / weight * 100) if weight > 0 else 0
            })
        
        # Between weights (except last one)
        if idx < len(known_weights):
            print("\n" + "-" * 70)
            print("Remove weight from platform.")
            input("Press ENTER to continue to next weight...")
    
    return all_data, summary_data

def get_known_weights():
    """Get list of known weights from user"""
    print("\n" + "=" * 70)
    print("WEIGHT RANGE SETUP")
    print("=" * 70)
    print("Enter the weights you will test (in grams)")
    print("Recommendation: Start light and increase progressively")
    print("Example: 0, 1000, 5000, 10000, 15000, 20000, 25000, 30000, 42650")
    print()
    print("Type 'done' when finished.")
    print()
    
    weights = []
    while True:
        weight_input = input(f"Weight #{len(weights) + 1} (or 'done'): ").strip()
        
        if weight_input.lower() == 'done':
            if len(weights) < 2:
                print("Please enter at least 2 weights!")
                continue
            break
        
        try:
            weight = float(weight_input)
            if weight < 0:
                print("Weight must be non-negative!")
                continue
            weights.append(weight)
            print(f"  Added: {weight}g")
        except ValueError:
            print("Invalid input. Please enter a number or 'done'")
    
    # Sort weights
    weights.sort()
    
    return weights

def save_data(all_data, summary_data):
    """Save collected data to CSV files"""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Detailed samples file
    samples_filename = f"weight_range_samples_{timestamp}.csv"
    print(f"\nSaving sample data to {samples_filename}...")
    
    with open(samples_filename, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow([
            'timestamp', 'elapsed_ms', 'known_weight_g', 
            'measured_weight_g', 'error_g', 'error_pct', 'stable'
        ])
        
        for sample in all_data:
            timestamp = datetime.now().isoformat()
            writer.writerow([
                timestamp,
                sample['elapsed_ms'],
                sample['known_weight'],
                sample['weight'],
                sample['error'],
                sample['error_pct'],
                sample['stable']
            ])
    
    print(f"[OK] Samples saved: {samples_filename}")
    
    # Summary file
    summary_filename = f"weight_range_summary_{timestamp}.csv"
    print(f"Saving summary data to {summary_filename}...")
    
    with open(summary_filename, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow([
            'known_weight_g', 'avg_measured_g', 'avg_error_g', 'error_pct'
        ])
        
        for row in summary_data:
            writer.writerow([
                row['known_weight'],
                row['avg_measured'],
                row['avg_error'],
                row['error_pct']
            ])
    
    print(f"[OK] Summary saved: {summary_filename}")
    
    return samples_filename, summary_filename

# ============================================================================
# MAIN
# ============================================================================

def main():
    os.system('cls' if os.name == 'nt' else 'clear')
    
    print("\n" + "=" * 70)
    print("  WEIGHT RANGE ACCURACY TESTER")
    print("=" * 70)
    print()
    print("This test measures accuracy across a range of weights.")
    print("All weights are placed at the CENTER of the platform.")
    print()
    print(f"Each weight: {SAMPLES_PER_WEIGHT} samples (~10 seconds).")
    print()
    print("Make sure:")
    print("  ✓ Platform is level and stable")
    print("  ✓ Load cell is properly installed")
    print("  ✓ Scale is tared (shows 0g)")
    print("  ✓ You have calibrated weights ready")
    print()
    
    # Get known weights
    known_weights = get_known_weights()
    
    # Connect to scale
    ser = connect_serial(SERIAL_PORT)
    if ser is None:
        sys.exit(1)
    
    # Show test plan
    print("\n" + "=" * 70)
    print("TEST PLAN")
    print("=" * 70)
    print(f"Weights to test: {len(known_weights)}")
    for w in known_weights:
        print(f"  • {w}g")
    print(f"\nSamples per weight: {SAMPLES_PER_WEIGHT}")
    print(f"Total measurements: {len(known_weights) * SAMPLES_PER_WEIGHT}")
    total_time_minutes = (len(known_weights) * 15) / 60
    print(f"Estimated total time: ~{total_time_minutes:.0f} minutes")
    print()
    
    input("Press ENTER to start testing...")
    
    # Collect data
    all_data, summary_data = collect_all_weights(ser, known_weights)
    
    # Save data
    samples_file, summary_file = save_data(all_data, summary_data)
    
    # Quick summary
    print("\n" + "=" * 70)
    print("QUICK SUMMARY")
    print("=" * 70)
    print(f"{'Weight':<15} {'Avg Measured':<15} {'Error':<15} {'Error %':<10}")
    print("-" * 70)
    for row in summary_data:
        print(f"{row['known_weight']:<15.1f} "
              f"{row['avg_measured']:<15.2f} "
              f"{row['avg_error']:<+15.2f} "
              f"{row['error_pct']:<+10.2f}%")
    print("=" * 70)
    
    # Summary
    print("\n" + "=" * 70)
    print("COLLECTION COMPLETE")
    print("=" * 70)
    print(f"Total samples collected: {len(all_data)}")
    print(f"Sample data saved to: {samples_file}")
    print(f"Summary data saved to: {summary_file}")
    print()
    print("Next step:")
    print(f"  python analyze_weight_range.py {summary_file}")
    print("=" * 70)
    
    ser.close()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n[STOPPED] Testing interrupted by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n[ERROR] {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)