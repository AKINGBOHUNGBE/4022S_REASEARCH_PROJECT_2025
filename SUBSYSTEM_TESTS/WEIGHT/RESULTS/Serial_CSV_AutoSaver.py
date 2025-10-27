import serial
import serial.tools.list_ports
import time
import threading
from datetime import datetime

BAUD_RATE = 115200

class MultiPointCalibrationLogger:
    def __init__(self, port, calibration_points):
        """
        calibration_points: list of weight values in grams
        Example: [0, 2500, 5000, 7500, 10000, 12500]
        """
        self.ser = serial.Serial(port, BAUD_RATE, timeout=1)
        time.sleep(2)
        
        # Store calibration configuration
        self.calibration_points = sorted(calibration_points)  # Sort for clarity
        self.num_points = len(calibration_points)
        
        # Generate filename with timestamp and number of points
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.output_file = f"CalibrationData_{self.num_points}Point_{timestamp}.csv"
        
        # Track samples per weight point
        self.samples_per_weight = {weight: 0 for weight in calibration_points}
        self.total_saved = 0
        
        # Open CSV file
        self.csv_file = open(self.output_file, 'w')
        self.running = True
        
        # Write header
        self.csv_file.write("Raw_ADC;weight\n")
        self.csv_file.flush()
        
        print(f"\n✓ CSV file created: {self.output_file}")
        print(f"✓ Calibration points configured: {self.num_points} points")
        print(f"  Weights: {', '.join([f'{w}g' for w in self.calibration_points])}")
        
    def start(self):
        # Start reading thread
        thread = threading.Thread(target=self.read_loop, daemon=True)
        thread.start()
        
    def read_loop(self):
        while self.running:
            if self.ser.in_waiting > 0:
                line = self.ser.readline().decode('utf-8', errors='ignore').strip()
                
                # Print to screen with color formatting
                if line.startswith(">>>"):
                    print(f"\033[93m{line}\033[0m")  # Yellow for progress
                elif "test" in line.lower() or "current adc" in line.lower():
                    print(f"\033[96m{line}\033[0m")  # Cyan for ADC readings
                elif "ERROR" in line or "error" in line.lower():
                    print(f"\033[91m{line}\033[0m")  # Red for errors
                elif "✓" in line or "complete" in line.lower():
                    print(f"\033[92m{line}\033[0m")  # Green for success
                else:
                    print(line)
                
                # Save data lines with semicolon (CSV format from STM32)
                if ';' in line:
                    parts = line.split(';')
                    if len(parts) >= 2:
                        try:
                            adc = int(parts[0].strip())
                            weight = int(parts[1].strip())
                            
                            # Validate weight is in our calibration points
                            if weight in self.samples_per_weight:
                                # Save to CSV
                                self.csv_file.write(f"{adc};{weight}\n")
                                self.csv_file.flush()
                                
                                # Update counters
                                self.samples_per_weight[weight] += 1
                                self.total_saved += 1
                                
                                # Progress update every 10 samples
                                if self.total_saved % 10 == 0:
                                    self.print_progress()
                        
                        except ValueError:
                            pass  # Not valid numbers, skip
            
            time.sleep(0.01)
    
    def print_progress(self):
        """Print collection progress for each weight point"""
        print(f"\n\033[92m{'='*60}")
        print(f"  COLLECTION PROGRESS (Total: {self.total_saved} samples)")
        print(f"{'='*60}\033[0m")
        
        for weight in self.calibration_points:
            count = self.samples_per_weight[weight]
            bar_length = 20
            filled = int((count / 100) * bar_length) if count <= 100 else bar_length
            bar = '█' * filled + '░' * (bar_length - filled)
            
            status = "✓ COMPLETE" if count >= 100 else f"{count}/100"
            color = "\033[92m" if count >= 100 else "\033[93m"
            
            print(f"{color}{weight:>6}g: [{bar}] {status}\033[0m")
        
        print(f"\033[92m{'='*60}\033[0m\n")
    
    def print_final_summary(self):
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
            print("\033[91m⚠ WARNING: Some points have insufficient data (<100 samples)\033[0m")
        
        print(f"\nData saved to: {self.output_file}")
        print(f"{'='*60}\n")
        
        return all_complete
    
    def send(self, cmd):
        """Send command to STM32"""
        self.ser.write((cmd + '\n').encode())
        self.ser.flush()
    
    def close(self):
        """Clean shutdown"""
        self.running = False
        time.sleep(0.5)
        
        # Print final summary
        all_complete = self.print_final_summary()
        
        # Close files
        self.csv_file.close()
        self.ser.close()
        
        return all_complete

def print_banner():
    """Print startup banner"""
    print("\n" + "="*60)
    print("  MULTI-POINT CALIBRATION DATA LOGGER")
    print("  Supports 3, 5, 6, 7+ calibration points")
    print("="*60)

def get_calibration_points():
    """Interactive configuration of calibration points"""
    print("\n" + "-"*60)
    print("  CALIBRATION CONFIGURATION")
    print("-"*60)
    
    print("\nHow many calibration points do you want?")
    print("  Recommended:")
    print("    • 3 points  - Minimum (basic non-linearity)")
    print("    • 5 points  - Good (better non-linearity compensation)")
    print("    • 6-7 points - Excellent (professional grade)")
    print("    • 10+ points - Overkill (but why not!)")
    
    while True:
        try:
            num_points = int(input("\nEnter number of calibration points (3-20): "))
            if 3 <= num_points <= 20:
                break
            print("  ⚠ Please enter a number between 3 and 20")
        except ValueError:
            print("  ⚠ Please enter a valid number")
    
    print(f"\n✓ Configuring {num_points}-point calibration")
    print("-"*60)
    
    # Suggest evenly spaced points
    print("\nSUGGESTIONS:")
    print("  Option A - Evenly spaced (recommended):")
    if num_points == 5:
        print("    0g, 2500g, 5000g, 7500g, 10000g")
    elif num_points == 6:
        print("    0g, 2000g, 4000g, 6000g, 8000g, 10000g")
    elif num_points == 7:
        print("    0g, 2000g, 4000g, 6000g, 8000g, 10000g, 12000g")
    
    print("\n  Option B - Focus on problem areas:")
    if num_points == 5:
        print("    0g, 2000g, 5000g, 8000g, 11000g")
    elif num_points == 6:
        print("    0g, 1000g, 3000g, 6000g, 9000g, 11000g")
    
    print("-"*60)
    print("\nEnter your calibration weight points:")
    print("  (Enter each weight in grams, one at a time)")
    
    calibration_points = []
    for i in range(num_points):
        while True:
            try:
                weight = int(input(f"  Point {i+1}/{num_points}: "))
                if weight < 0:
                    print("    ⚠ Weight cannot be negative")
                    continue
                if weight in calibration_points:
                    print("    ⚠ Duplicate weight! Enter a different value")
                    continue
                calibration_points.append(weight)
                break
            except ValueError:
                print("    ⚠ Please enter a valid number")
    
    # Sort and display
    calibration_points.sort()
    
    print("\n" + "-"*60)
    print("✓ Calibration points configured:")
    for i, weight in enumerate(calibration_points, 1):
        print(f"  Point {i}: {weight}g")
    print("-"*60)
    
    # Confirm
    confirm = input("\nIs this correct? (yes/no): ").lower()
    if confirm not in ['yes', 'y']:
        print("\nRestarting configuration...\n")
        return get_calibration_points()
    
    return calibration_points

def select_port():
    """Select serial port"""
    print("\n" + "="*60)
    print("  PORT SELECTION")
    print("="*60)
    
    ports = serial.tools.list_ports.comports()
    if not ports:
        print("⚠ No serial ports found!")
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
            print("  ⚠ Please enter a number")

def print_instructions(calibration_points):
    """Print data collection instructions"""
    print("\n" + "="*60)
    print("  DATA COLLECTION INSTRUCTIONS")
    print("="*60)
    print("\nFor each weight point:")
    print("  1. Place the weight on the scale")
    print("  2. Wait for it to stabilize")
    print("  3. Type the weight value and press Enter")
    print("  4. Wait for 100 samples to be collected (~25 seconds)")
    print("  5. Move to the next weight")
    
    print("\nYour calibration sequence:")
    for i, weight in enumerate(calibration_points, 1):
        print(f"  {i}. Place {weight}g and type: {weight}")
    
    print("\nOther commands:")
    print("  • Type 'test' - See current ADC reading")
    print("  • Type 'status' - Show collection progress")
    print("  • Type 'quit' - Finish and save data")
    print("="*60 + "\n")

def main():
    print_banner()
    
    # Get calibration configuration
    calibration_points = get_calibration_points()
    
    # Select port
    port = select_port()
    if not port:
        return
    
    print(f"\nConnecting to {port}...")
    
    try:
        # Create logger
        logger = MultiPointCalibrationLogger(port, calibration_points)
        logger.start()
        
        # Print instructions
        print_instructions(calibration_points)
        
        # Main input loop
        try:
            while True:
                cmd = input(">>> ").strip()
                
                if cmd.lower() == 'quit':
                    print("\nFinishing data collection...\n")
                    break
                elif cmd.lower() == 'status':
                    logger.print_progress()
                elif cmd.lower() in ['help', '?']:
                    print_instructions(calibration_points)
                else:
                    logger.send(cmd)
        
        except KeyboardInterrupt:
            print("\n\nInterrupted by user...\n")
        
        finally:
            # Close and get completion status
            all_complete = logger.close()
            
            if all_complete:
                print("\n\033[92m✓ SUCCESS! Ready for calibration analysis.\033[0m")
                print(f"\nNext step: Run polynomial calibration analysis on:")
                print(f"  {logger.output_file}")
            else:
                print("\n\033[91m⚠ INCOMPLETE DATA COLLECTION\033[0m")
                print("Some weight points have insufficient samples.")
                print("You may need to re-run the collection.\n")
            
            input("\nPress Enter to exit...")
    
    except serial.SerialException as e:
        print(f"\n\033[91m✗ ERROR: Could not connect to {port}\033[0m")
        print(f"  {str(e)}")
        input("\nPress Enter to exit...")
    except Exception as e:
        print(f"\n\033[91m✗ UNEXPECTED ERROR:\033[0m")
        print(f"  {str(e)}")
        input("\nPress Enter to exit...")

if __name__ == "__main__":
    main()