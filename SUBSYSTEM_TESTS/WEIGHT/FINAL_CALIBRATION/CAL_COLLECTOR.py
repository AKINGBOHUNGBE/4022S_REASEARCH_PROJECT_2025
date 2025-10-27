#!/usr/bin/env python3
"""
Multi-Point Calibration Data Collector for STM32WL55 + HX711
Interactive configuration with real-time progress tracking

Usage:
    python calibration_collector.py
"""

import serial
import serial.tools.list_ports
import time
import threading
from datetime import datetime
import sys

BAUD_RATE = 115200

class CalibrationCollector:
    def __init__(self, port, calibration_points):
        self.ser = serial.Serial(port, BAUD_RATE, timeout=1)
        time.sleep(2)
        
        self.calibration_points = sorted(calibration_points)
        self.num_points = len(calibration_points)
        
        # Generate filename
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.output_file = f"calibration_{self.num_points}pt_{timestamp}.csv"
        
        # Track samples per weight
        self.samples_per_weight = {weight: 0 for weight in calibration_points}
        self.total_saved = 0
        self.current_collecting_weight = None
        
        # Open CSV file
        self.csv_file = open(self.output_file, 'w')
        self.csv_file.write("Raw_ADC,Weight_g\n")
        self.csv_file.flush()
        
        self.running = True
        
        print(f"\n✓ CSV file created: {self.output_file}")
        print(f"✓ Calibration points: {self.num_points} points")
        print(f"  Weights: {', '.join([f'{w}g' for w in self.calibration_points])}\n")
    
    def start_reading(self):
        """Background thread to read serial data"""
        thread = threading.Thread(target=self._read_loop, daemon=True)
        thread.start()
    
    def _read_loop(self):
        """Read from serial and save data"""
        while self.running:
            if self.ser.in_waiting > 0:
                line = self.ser.readline().decode('utf-8', errors='ignore').strip()
                
                if line:
                    # Color formatting
                    if line.startswith(">>>"):
                        print(f"\033[93m{line}\033[0m")  # Yellow
                    elif "ERROR" in line or "error" in line.lower():
                        print(f"\033[91m{line}\033[0m")  # Red
                    elif "✓" in line or "READY" in line or "EXCELLENT" in line:
                        print(f"\033[92m{line}\033[0m")  # Green
                    elif "NOT_READY" in line or "UNSTABLE" in line:
                        print(f"\033[91m{line}\033[0m")  # Red
                    elif line == "Raw_ADC,Weight_g":
                        pass  # Skip header echo
                    elif "," in line and self.current_collecting_weight is not None:
                        # This is data - save it
                        try:
                            parts = line.split(',')
                            adc = int(parts[0])
                            weight = int(parts[1])
                            
                            if weight in self.samples_per_weight:
                                self.csv_file.write(f"{adc},{weight}\n")
                                self.csv_file.flush()
                                
                                self.samples_per_weight[weight] += 1
                                self.total_saved += 1
                                
                                # Show progress every 25 samples
                                if self.samples_per_weight[weight] % 25 == 0:
                                    self._print_progress_inline()
                        except (ValueError, IndexError):
                            print(line)  # Print if not data
                    else:
                        print(line)
            
            time.sleep(0.01)
    
    def _print_progress_inline(self):
        """Print compact progress update"""
        weight = self.current_collecting_weight
        if weight is not None:
            count = self.samples_per_weight[weight]
            bar_length = 20
            filled = min(int((count / 100) * bar_length), bar_length)
            bar = '█' * filled + '░' * (bar_length - filled)
            
            print(f"\033[96m  {weight}g: [{bar}] {count}/100\033[0m")
    
    def print_full_progress(self):
        """Print detailed progress for all weights"""
        print(f"\n\033[92m{'='*60}")
        print(f"  COLLECTION PROGRESS (Total: {self.total_saved} samples)")
        print(f"{'='*60}\033[0m")
        
        for weight in self.calibration_points:
            count = self.samples_per_weight[weight]
            bar_length = 20
            filled = min(int((count / 100) * bar_length), bar_length)
            bar = '█' * filled + '░' * (bar_length - filled)
            
            status = "✓ COMPLETE" if count >= 100 else f"{count}/100"
            color = "\033[92m" if count >= 100 else "\033[93m"
            
            print(f"{color}{weight:>6}g: [{bar}] {status}\033[0m")
        
        print(f"\033[92m{'='*60}\033[0m\n")
    
    def send_command(self, cmd):
        """Send command to firmware"""
        self.ser.write((cmd + '\n').encode())
        self.ser.flush()
    
    def collect_weight(self, weight):
        """Initiate collection for a specific weight"""
        if weight not in self.calibration_points:
            print(f"\033[91m⚠ {weight}g is not in your calibration plan!\033[0m")
            print(f"   Expected weights: {self.calibration_points}")
            return False
        
        self.current_collecting_weight = weight
        self.send_command(str(weight))
        return True
    
    def check_ready(self):
        """Check if scale is stable"""
        self.send_command("ready")
        time.sleep(1.5)  # Wait for response
    
    def test_stability(self):
        """Run stability test"""
        self.send_command("test")
        time.sleep(3)  # Wait for test to complete
    
    def close(self):
        """Clean shutdown with summary"""
        self.running = False
        time.sleep(0.5)
        
        self._print_final_summary()
        
        self.csv_file.close()
        self.ser.close()
        
        return all(count >= 100 for count in self.samples_per_weight.values())
    
    def _print_final_summary(self):
        """Print final collection summary"""
        print(f"\n\n{'='*60}")
        print(f"  FINAL COLLECTION SUMMARY")
        print(f"{'='*60}")
        print(f"\nTotal samples collected: {self.total_saved}")
        print(f"\nBreakdown by weight:")
        
        all_complete = True
        for weight in self.calibration_points:
            count = self.samples_per_weight[weight]
            status = "✓ COMPLETE" if count >= 100 else "⚠ INCOMPLETE"
            color = "\033[92m" if count >= 100 else "\033[91m"
            
            print(f"  {color}{weight:>6}g: {count:>3} samples {status}\033[0m")
            
            if count < 100:
                all_complete = False
        
        print(f"\n{'='*60}")
        
        if all_complete:
            print("\033[92m✓ All calibration points have sufficient data!\033[0m")
        else:
            print("\033[91m⚠ Some points have insufficient data (<100 samples)\033[0m")
        
        print(f"\nData saved to: {self.output_file}")
        print(f"{'='*60}\n")

# ============================================================================
# CONFIGURATION FUNCTIONS
# ============================================================================

def print_banner():
    print("\n" + "="*70)
    print("  MULTI-POINT CALIBRATION DATA COLLECTOR")
    print("  STM32WL55 + HX711 Load Cell System")
    print("="*70)

def get_calibration_points():
    """Interactive configuration"""
    print("\n" + "-"*70)
    print("  CALIBRATION CONFIGURATION")
    print("-"*70)
    
    print("\nHow many calibration points do you want?")
    print("  Recommended:")
    print("    • 5 points   - Minimum for piecewise (0, 7, 14, 21, 28 kg)")
    print("    • 8 points   - Good piecewise accuracy")
    print("    • 10+ points - Excellent (professional grade)")
    
    while True:
        try:
            num_points = int(input("\nEnter number of points (3-15): "))
            if 3 <= num_points <= 15:
                break
            print("  ⚠ Please enter 3-15 points")
        except ValueError:
            print("  ⚠ Please enter a valid number")
    
    print(f"\n✓ Configuring {num_points}-point calibration")
    print("-"*70)
    
    # Suggestions
    print("\nSUGGESTED weight distributions:")
    if num_points == 5:
        print("  Option A: 0, 5600, 11200, 16800, 22400, 28000 (even 5.6kg steps)")
    elif num_points == 8:
        print("  Option A: 0, 4000, 8000, 12000, 16000, 20000, 24000, 28000")
    elif num_points == 10:
        print("  Option A: 0, 2800, 5600, 8400, 11200, 14000, 16800, 19600, 22400, 25200, 28000")
    
    print("\n  Or enter your custom values below")
    print("-"*70)
    
    print("\nEnter your calibration weights (in grams):")
    calibration_points = []
    
    for i in range(num_points):
        while True:
            try:
                weight_str = input(f"  Point {i+1}/{num_points}: ")
                weight = int(weight_str)
                
                if weight < 0:
                    print("    ⚠ Weight cannot be negative")
                    continue
                if weight in calibration_points:
                    print("    ⚠ Duplicate! Enter different value")
                    continue
                
                calibration_points.append(weight)
                break
            except ValueError:
                print("    ⚠ Enter a valid number")
    
    calibration_points.sort()
    
    print("\n" + "-"*70)
    print("✓ Your calibration plan:")
    for i, weight in enumerate(calibration_points, 1):
        print(f"  Point {i}: {weight}g")
    print("-"*70)
    
    confirm = input("\nIs this correct? (yes/no): ").lower()
    if confirm not in ['yes', 'y']:
        print("\nRestarting configuration...\n")
        return get_calibration_points()
    
    return calibration_points

def select_port():
    """Select serial port"""
    print("\n" + "="*70)
    print("  PORT SELECTION")
    print("="*70)
    
    ports = serial.tools.list_ports.comports()
    if not ports:
        print("\033[91m⚠ No serial ports found!\033[0m")
        return None
    
    print("\nAvailable ports:")
    for i, p in enumerate(ports, 1):
        print(f"  {i}. {p.device} - {p.description}")
    
    while True:
        try:
            choice = int(input("\nSelect port number: ")) - 1
            if 0 <= choice < len(ports):
                return ports[choice].device
            print("  ⚠ Invalid selection")
        except ValueError:
            print("  ⚠ Enter a number")

def print_instructions(calibration_points):
    """Print collection instructions"""
    print("\n" + "="*70)
    print("  DATA COLLECTION INSTRUCTIONS")
    print("="*70)
    print("\nFor each weight point:")
    print("  1. Place the weight on the load cell")
    print("  2. Wait 10 seconds for stabilization")
    print("  3. Type the weight value and press Enter")
    print("  4. System collects 100 samples automatically (~25 sec)")
    print("  5. Move to next weight")
    
    print("\nYour collection sequence:")
    for i, weight in enumerate(calibration_points, 1):
        print(f"  {i}. Place {weight}g → type: {weight}")
    
    print("\nOther commands:")
    print("  • 'test'    - Check current stability")
    print("  • 'status'  - Show collection progress")
    print("  • 'ready'   - Check if scale is stable")
    print("  • 'quit'    - Finish and save")
    print("="*70 + "\n")

# ============================================================================
# MAIN
# ============================================================================

def main():
    print_banner()
    
    # Configuration
    calibration_points = get_calibration_points()
    port = select_port()
    
    if not port:
        return
    
    print(f"\n✓ Connecting to {port}...")
    
    try:
        collector = CalibrationCollector(port, calibration_points)
        collector.start_reading()
        
        time.sleep(2)  # Let firmware stabilize
        
        print_instructions(calibration_points)
        
        print("\033[92m✓ System ready! Begin placing weights.\033[0m\n")
        
        # Main input loop
        try:
            while True:
                cmd = input(">>> ").strip()
                
                if not cmd:
                    continue
                
                if cmd.lower() == 'quit':
                    print("\n\033[93mFinishing collection...\033[0m\n")
                    break
                elif cmd.lower() == 'status':
                    collector.print_full_progress()
                elif cmd.lower() == 'test':
                    collector.test_stability()
                elif cmd.lower() == 'ready':
                    collector.check_ready()
                elif cmd.lower() in ['help', '?']:
                    print_instructions(calibration_points)
                else:
                    # Try to parse as weight
                    try:
                        weight = int(cmd)
                        collector.collect_weight(weight)
                    except ValueError:
                        print(f"\033[91m⚠ Unknown command: {cmd}\033[0m")
        
        except KeyboardInterrupt:
            print("\n\n\033[93mInterrupted by user\033[0m\n")
        
        finally:
            all_complete = collector.close()
            
            if all_complete:
                print("\n\033[92m✓ SUCCESS! Ready for analysis.\033[0m")
                print(f"\nNext step:")
                print(f"    python calibration_analyzer.py {collector.output_file}\n")
            else:
                print("\n\033[91m⚠ INCOMPLETE DATA\033[0m")
                print("Some weight points need more samples.\n")
    
    except serial.SerialException as e:
        print(f"\n\033[91m✗ ERROR: Could not connect to {port}\033[0m")
        print(f"  {str(e)}\n")
    except Exception as e:
        print(f"\n\033[91m✗ UNEXPECTED ERROR:\033[0m")
        print(f"  {str(e)}\n")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nStopped by user\n")