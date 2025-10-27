"""
Interactive Load Cell Data Collector
Collects data for filter comparison testing with known weights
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
SAMPLES_PER_WEIGHT = 100  # Number of readings per weight

# ============================================================================
# FILTER TYPES
# ============================================================================
FILTER_TYPES = {
    '1': 'NO_FILTER',
    '2': 'MEDIAN_ONLY',
    '3': 'MOVING_AVG_ONLY',
    '4': 'BOTH_FILTERS'
}

# ============================================================================
# FUNCTIONS
# ============================================================================

def clear_screen():
    """Clear terminal screen"""
    os.system('cls' if os.name == 'nt' else 'clear')

def print_header():
    """Print application header"""
    print("\n" + "=" * 70)
    print("  INTERACTIVE LOAD CELL DATA COLLECTOR")
    print("=" * 70)
    print()

def select_filter_type():
    """Let user select which firmware version they're testing"""
    print("Which firmware version are you testing?")
    print()
    print("  1. NO FILTERS (Version 1)")
    print("  2. MEDIAN FILTER ONLY (Version 2)")
    print("  3. MOVING AVERAGE ONLY (Version 3)")
    print("  4. BOTH FILTERS (Version 4)")
    print()
    
    while True:
        choice = input("Enter choice (1-4): ").strip()
        if choice in FILTER_TYPES:
            return choice, FILTER_TYPES[choice]
        print("Invalid choice. Please enter 1, 2, 3, or 4.")

def get_known_weights():
    """Get list of known weights from user"""
    print("\n" + "-" * 70)
    print("KNOWN WEIGHTS SETUP")
    print("-" * 70)
    print("Enter the weights you will test (in grams)")
    print("Enter one weight per line. Type 'done' when finished.")
    print("Example: 0, 100, 200, 500")
    print()
    
    weights = []
    while True:
        weight_input = input(f"Weight #{len(weights) + 1} (or 'done'): ").strip()
        
        if weight_input.lower() == 'done':
            if len(weights) == 0:
                print("Please enter at least one weight!")
                continue
            break
        
        try:
            weight = float(weight_input)
            weights.append(weight)
            print(f"  Added: {weight}g")
        except ValueError:
            print("Invalid input. Please enter a number or 'done'")
    
    return weights

def connect_serial(port):
    """Connect to serial port"""
    print(f"\nConnecting to {port}...")
    try:
        ser = serial.Serial(port, BAUD_RATE, timeout=1)
        time.sleep(2)  # Wait for connection
        ser.reset_input_buffer()
        print("[OK] Connected to scale\n")
        return ser
    except Exception as e:
        print(f"[ERROR] Could not connect: {e}")
        return None

def read_weight(ser):
    """Read weight from scale"""
    # Clear any existing data
    ser.reset_input_buffer()
    
    # Wait for a weight reading
    max_attempts = 10
    for _ in range(max_attempts):
        if ser.in_waiting:
            try:
                line = ser.readline().decode('utf-8').strip()
                # Look for "Weight: XXX g" format
                if "Weight:" in line:
                    # Extract number
                    weight_str = line.split("Weight:")[1].replace("g", "").strip()
                    return float(weight_str)
            except:
                pass
        time.sleep(0.1)
    
    return None

def collect_weight_data(ser, known_weight, sample_count):
    """Collect data for a specific weight"""
    print(f"\n>>> PLACE {known_weight}g ON SCALE <<<")
    input("Press ENTER when weight is on scale and stable...")
    
    print(f"\nCollecting {sample_count} samples...")
    print("(Keep scale stable, don't touch)")
    print()
    
    samples = []
    start_time = time.time()
    
    for i in range(sample_count):
        weight = read_weight(ser)
        
        if weight is not None:
            elapsed_ms = int((time.time() - start_time) * 1000)
            samples.append({
                'elapsed_ms': elapsed_ms,
                'known_weight': known_weight,
                'measured_weight': weight
            })
            
            # Progress update
            if (i + 1) % 10 == 0:
                print(f"  [{i+1}/{sample_count}] Measured: {weight:.1f}g (Expected: {known_weight}g)")
        else:
            print(f"  [WARNING] Failed to read sample {i+1}")
    
    print(f"\n[OK] Collected {len(samples)} samples for {known_weight}g")
    
    # Calculate statistics
    if samples:
        measured = [s['measured_weight'] for s in samples]
        avg = sum(measured) / len(measured)
        error = avg - known_weight
        print(f"  Average: {avg:.2f}g")
        print(f"  Error: {error:+.2f}g")
        print(f"  Std Dev: {(sum((x - avg)**2 for x in measured) / len(measured))**0.5:.2f}g")
    
    return samples

def save_data(filter_type, all_samples):
    """Save collected data to CSV"""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"loadcell_{filter_type}_{timestamp}.csv"
    
    print(f"\nSaving data to {filename}...")
    
    with open(filename, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        
        # Header
        writer.writerow(['timestamp', 'elapsed_ms', 'known_weight_g', 'measured_weight_g', 'error_g'])
        
        # Data
        for sample in all_samples:
            timestamp = datetime.now().isoformat()
            error = sample['measured_weight'] - sample['known_weight']
            writer.writerow([
                timestamp,
                sample['elapsed_ms'],
                sample['known_weight'],
                sample['measured_weight'],
                error
            ])
    
    print(f"[OK] Data saved: {filename}")
    return filename

def print_summary(filter_type, known_weights, all_samples):
    """Print collection summary"""
    print("\n" + "=" * 70)
    print("COLLECTION SUMMARY")
    print("=" * 70)
    print(f"Filter Type: {filter_type}")
    print(f"Weights Tested: {len(known_weights)}")
    print(f"Total Samples: {len(all_samples)}")
    print()
    
    # Per-weight statistics
    for weight in known_weights:
        weight_samples = [s['measured_weight'] for s in all_samples if s['known_weight'] == weight]
        if weight_samples:
            avg = sum(weight_samples) / len(weight_samples)
            error = avg - weight
            std = (sum((x - avg)**2 for x in weight_samples) / len(weight_samples))**0.5
            print(f"  {weight}g: Avg={avg:.2f}g, Error={error:+.2f}g, StdDev={std:.2f}g")
    
    print("=" * 70)

# ============================================================================
# MAIN
# ============================================================================

def main():
    clear_screen()
    print_header()
    
    # Step 1: Select filter type
    filter_choice, filter_type = select_filter_type()
    
    # Step 2: Get known weights
    known_weights = get_known_weights()
    
    # Step 3: Connect to scale
    ser = connect_serial(SERIAL_PORT)
    if ser is None:
        sys.exit(1)
    
    # Step 4: Instructions
    print("\n" + "=" * 70)
    print("DATA COLLECTION PROCEDURE")
    print("=" * 70)
    print(f"You will test {len(known_weights)} different weights:")
    for w in known_weights:
        print(f"  - {w}g")
    print()
    print(f"For each weight, {SAMPLES_PER_WEIGHT} samples will be collected.")
    print("Make sure the scale is tared (shows 0g) before starting.")
    print()
    input("Press ENTER to start data collection...")
    
    # Step 5: Collect data for each weight
    all_samples = []
    
    for i, weight in enumerate(known_weights):
        print("\n" + "=" * 70)
        print(f"WEIGHT {i+1} of {len(known_weights)}")
        print("=" * 70)
        
        samples = collect_weight_data(ser, weight, SAMPLES_PER_WEIGHT)
        all_samples.extend(samples)
        
        if i < len(known_weights) - 1:
            print("\nRemove weight from scale.")
            input("Press ENTER to continue to next weight...")
    
    # Step 6: Save data
    filename = save_data(filter_type, all_samples)
    
    # Step 7: Summary
    print_summary(filter_type, known_weights, all_samples)
    
    # Cleanup
    ser.close()
    
    # Next steps
    print("\nNEXT STEPS:")
    print(f"1. Upload the next firmware version to your board")
    print(f"2. Run this script again to collect data for that version")
    print(f"3. After collecting data for ALL 4 versions, run:")
    print(f"   python analyze_filters.py")
    print()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n[STOPPED] Data collection interrupted by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n[ERROR] {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)