"""
Load Cell Positional Accuracy Tester - Enhanced Version
Tests accuracy at 9 positions: 4 corners, 4 edges, and center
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

# 9 Positions in 3x3 grid
POSITIONS = {
    # Top row
    'CORNER_NW': 'Northwest Corner (Top-Left)',
    'EDGE_N': 'North Edge (Top-Center)',
    'CORNER_NE': 'Northeast Corner (Top-Right)',
    
    # Middle row
    'EDGE_W': 'West Edge (Middle-Left)',
    'CENTER': 'Center',
    'EDGE_E': 'East Edge (Middle-Right)',
    
    # Bottom row
    'CORNER_SW': 'Southwest Corner (Bottom-Left)',
    'EDGE_S': 'South Edge (Bottom-Center)',
    'CORNER_SE': 'Southeast Corner (Bottom-Right)'
}

# Grid positions for visualization (row, col)
GRID_POSITIONS = {
    'CORNER_NW': (0, 0),
    'EDGE_N': (0, 1),
    'CORNER_NE': (0, 2),
    'EDGE_W': (1, 0),
    'CENTER': (1, 1),
    'EDGE_E': (1, 2),
    'CORNER_SW': (2, 0),
    'EDGE_S': (2, 1),
    'CORNER_SE': (2, 2)
}

# Collection parameters
STABILIZATION_TIME = 3.0      # Wait 3 seconds for filters to stabilize
SAMPLES_PER_POSITION = 10     # Just take 10 samples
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
                if -1000 < weight < 50000:
                    return weight, is_stable
        except (ValueError, IndexError):
            pass
    
    return None, False

def wait_for_stable_reading(ser, timeout=10):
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
            # Check if weight is stable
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
        
        time.sleep(0.25)  # Match firmware display interval
    
    # Timeout - return last reading if we got any
    if last_weight is not None:
        print(f" [TIMEOUT - Using {last_weight:.1f}g]")
        return last_weight
    
    print(" [FAILED]")
    return None

def collect_samples(ser, num_samples):
    """
    Collect fixed number of samples
    If weight doesn't change (filters stable), use same value
    """
    samples = []
    last_weight = None
    
    print(f"  Collecting {num_samples} samples...")
    
    start_time = time.time()
    sample_count = 0
    
    while sample_count < num_samples:
        weight, is_stable = read_weight_with_stability(ser)
        
        if weight is not None:
            # Got a reading - use it
            elapsed_ms = int((time.time() - start_time) * 1000)
            samples.append({
                'elapsed_ms': elapsed_ms,
                'weight': weight,
                'stable': is_stable
            })
            sample_count += 1
            last_weight = weight
            
            print(f"    [{sample_count}/{num_samples}] {weight:.1f}g {'[STABLE]' if is_stable else ''}")
        
        elif last_weight is not None:
            # No new reading, but we have a previous value - reuse it
            elapsed_ms = int((time.time() - start_time) * 1000)
            samples.append({
                'elapsed_ms': elapsed_ms,
                'weight': last_weight,
                'stable': True  # Assume stable if reusing value
            })
            sample_count += 1
            
            print(f"    [{sample_count}/{num_samples}] {last_weight:.1f}g [REUSED]")
        
        time.sleep(0.25)  # Match firmware display rate
    
    # Show collection summary
    total_time = time.time() - start_time
    print(f"\n  ✓ Collected {len(samples)} samples in {total_time:.1f}s")
    
    return samples

# ============================================================================
# DATA COLLECTION
# ============================================================================

def test_position(ser, position_name, position_desc, known_weight):
    """Test weight at a specific position"""
    
    print("\n" + "=" * 70)
    print(f"TESTING POSITION: {position_desc}")
    print("=" * 70)
    print(f"Known weight: {known_weight}g")
    print()
    
    # Instructions with grid visualization
    row, col = GRID_POSITIONS[position_name]
    grid_display = [
        ['[ ]', '[ ]', '[ ]'],
        ['[ ]', '[ ]', '[ ]'],
        ['[ ]', '[ ]', '[ ]']
    ]
    grid_display[row][col] = '[X]'
    
    print("Position in box (top view):")
    print("  " + "  ".join(grid_display[0]))
    print("  " + "  ".join(grid_display[1]))
    print("  " + "  ".join(grid_display[2]))
    print()
    
    print(f"📍 Place {known_weight}g weight at: {position_desc}")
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
        response = input("Skip this position? (y/n): ")
        if response.lower() == 'y':
            return None
        else:
            sys.exit(1)
    
    # Show initial reading
    error = stable_weight - known_weight
    print(f"\n  Initial reading: {stable_weight:.2f}g")
    print(f"  Error: {error:+.2f}g ({(error/known_weight*100):+.1f}%)")
    print()
    
    # Collect samples
    samples = collect_samples(ser, SAMPLES_PER_POSITION)
    
    # Calculate statistics
    weights = [s['weight'] for s in samples]
    avg_weight = sum(weights) / len(weights)
    std_dev = (sum((w - avg_weight)**2 for w in weights) / len(weights))**0.5
    avg_error = avg_weight - known_weight
    
    print()
    print(f"  [OK] Collected {len(samples)} samples")
    print(f"  Average: {avg_weight:.2f}g")
    print(f"  Std Dev: {std_dev:.2f}g")
    print(f"  Average Error: {avg_error:+.2f}g ({(avg_error/known_weight*100):+.1f}%)")
    
    # Add metadata to samples
    for sample in samples:
        sample['position'] = position_name
        sample['position_desc'] = position_desc
        sample['known_weight'] = known_weight
        sample['error'] = sample['weight'] - known_weight
        sample['grid_row'] = row
        sample['grid_col'] = col
    
    return samples

def collect_all_positions(ser, known_weights):
    """Collect data for all positions and weights"""
    
    all_data = []
    
    for weight in known_weights:
        print("\n" + "█" * 70)
        print(f"█ TESTING WEIGHT: {weight}g")
        print("█" * 70)
        
        # Test each position
        for pos_key, pos_desc in POSITIONS.items():
            samples = test_position(ser, pos_key, pos_desc, weight)
            
            if samples:
                all_data.extend(samples)
            
            # Between positions
            if pos_key != list(POSITIONS.keys())[-1]:
                print("\nRemove weight from current position.")
                input("Press ENTER to continue to next position...")
        
        # Between weights
        if weight != known_weights[-1]:
            print("\n" + "=" * 70)
            print("WEIGHT TEST COMPLETE")
            print("=" * 70)
            print("Remove all weight from the box.")
            input("Press ENTER to continue to next weight...")
    
    return all_data

def get_known_weights():
    """Get list of known weights from user"""
    print("\n" + "=" * 70)
    print("KNOWN WEIGHTS SETUP")
    print("=" * 70)
    print("Enter the weights you will test (in grams)")
    print("Recommendation: Start with one weight (e.g., 1000g or 5000g)")
    print("Type 'done' when finished.")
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
            if weight <= 0:
                print("Weight must be positive!")
                continue
            weights.append(weight)
            print(f"  Added: {weight}g")
        except ValueError:
            print("Invalid input. Please enter a number or 'done'")
    
    return weights

def save_data(all_data):
    """Save collected data to CSV"""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"positional_accuracy_{timestamp}.csv"
    
    print(f"\nSaving data to {filename}...")
    
    with open(filename, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        
        # Header
        writer.writerow([
            'timestamp', 'elapsed_ms', 'position', 'position_desc',
            'grid_row', 'grid_col',
            'known_weight_g', 'measured_weight_g', 'error_g', 'stable'
        ])
        
        # Data
        for sample in all_data:
            timestamp = datetime.now().isoformat()
            writer.writerow([
                timestamp,
                sample['elapsed_ms'],
                sample['position'],
                sample['position_desc'],
                sample['grid_row'],
                sample['grid_col'],
                sample['known_weight'],
                sample['weight'],
                sample['error'],
                sample['stable']
            ])
    
    print(f"[OK] Data saved: {filename}")
    return filename

# ============================================================================
# MAIN
# ============================================================================

def main():
    os.system('cls' if os.name == 'nt' else 'clear')
    
    print("\n" + "=" * 70)
    print("  LOAD CELL POSITIONAL ACCURACY TESTER - ENHANCED")
    print("=" * 70)
    print()
    print("This test measures how weight position affects accuracy.")
    print()
    print("You will place known weights at 9 positions in a 3×3 grid:")
    print()
    print("  NW Corner    North Edge    NE Corner")
    print("  West Edge      Center      East Edge")
    print("  SW Corner    South Edge    SE Corner")
    print()
    print(f"Each position: {SAMPLES_PER_POSITION} samples (~10 seconds).")
    print()
    print("Make sure:")
    print("  ✓ Box is level and stable")
    print("  ✓ Load cell is installed")
    print("  ✓ Scale is tared (shows 0g)")
    print("  ✓ You have reference weights ready")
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
    print(f"\nPositions per weight: {len(POSITIONS)} (3×3 grid)")
    print(f"Samples per position: {SAMPLES_PER_POSITION}")
    print(f"Total measurements: {len(known_weights) * len(POSITIONS) * SAMPLES_PER_POSITION}")
    total_time_minutes = (len(known_weights) * len(POSITIONS) * 10) / 60
    print(f"Estimated total time: ~{total_time_minutes:.0f} minutes")
    print()
    
    input("Press ENTER to start testing...")
    
    # Collect data
    all_data = collect_all_positions(ser, known_weights)
    
    # Save data
    filename = save_data(all_data)
    
    # Summary
    print("\n" + "=" * 70)
    print("COLLECTION COMPLETE")
    print("=" * 70)
    print(f"Total samples collected: {len(all_data)}")
    print(f"Data saved to: {filename}")
    print()
    print("Next step:")
    print(f"  python analyze_positional_accuracy.py {filename}")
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