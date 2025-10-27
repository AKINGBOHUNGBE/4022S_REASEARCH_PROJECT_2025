#!/usr/bin/env python3
"""
Calibration Data Collector for STM32 Load Cell Scale
Collects measurements from all three calibration methods and logs to CSV
"""

import serial
import serial.tools.list_ports
import csv
import time
from datetime import datetime
import sys

class CalibrationCollector:
    def __init__(self, port=None, baudrate=115200):
        self.port = port
        self.baudrate = baudrate
        self.ser = None
        self.csv_file = None
        self.csv_writer = None
        self.measurements = []
        
    def list_ports(self):
        """List all available serial ports"""
        ports = serial.tools.list_ports.comports()
        print("\nAvailable Serial Ports:")
        print("-" * 50)
        for i, port in enumerate(ports):
            print(f"{i}: {port.device} - {port.description}")
        print("-" * 50)
        return [port.device for port in ports]
    
    def connect(self):
        """Connect to the STM32 device"""
        if self.port is None:
            available_ports = self.list_ports()
            if not available_ports:
                print("ERROR: No serial ports found!")
                return False
            
            port_idx = input("\nEnter port number to connect: ")
            try:
                self.port = available_ports[int(port_idx)]
            except (ValueError, IndexError):
                print("ERROR: Invalid port selection!")
                return False
        
        try:
            print(f"\nConnecting to {self.port} at {self.baudrate} baud...")
            self.ser = serial.Serial(self.port, self.baudrate, timeout=2)
            time.sleep(2)  # Wait for device to initialize
            
            # Clear any existing data
            self.ser.reset_input_buffer()
            
            print("✓ Connected successfully!")
            return True
            
        except serial.SerialException as e:
            print(f"ERROR: Could not connect - {e}")
            return False
    
    def send_command(self, cmd):
        """Send command to STM32"""
        if self.ser and self.ser.is_open:
            self.ser.write(f"{cmd}\n".encode())
            time.sleep(0.1)
    
    def read_until_prompt(self, timeout=5):
        """Read serial data until we get back to a stable state"""
        start_time = time.time()
        lines = []
        
        while time.time() - start_time < timeout:
            if self.ser.in_waiting:
                line = self.ser.readline().decode('utf-8', errors='ignore').strip()
                if line:
                    lines.append(line)
                    print(f"  {line}")
        
        return lines
    
    def tare_scale(self):
        """Tare the scale"""
        print("\n" + "="*50)
        print("TARING SCALE")
        print("="*50)
        input("Remove all weight from scale and press ENTER...")
        
        self.send_command('t')
        self.read_until_prompt(timeout=5)
        print("✓ Tare complete!")
    
    def enable_csv_mode(self):
        """Enable CSV output mode on device"""
        print("\nEnabling CSV mode on device...")
        self.send_command('c')
        time.sleep(0.5)
        self.ser.reset_input_buffer()
        print("✓ CSV mode enabled")
    
    def measure_weight(self, known_weight):
        """Measure weight with all three calibration methods"""
        print(f"\nMeasuring with known weight: {known_weight}g")
        print("  Waiting for stable reading...")
        
        # Send measurement command
        cmd = f"w{known_weight}"
        self.send_command(cmd)
        
        # Wait a bit for measurement to complete
        time.sleep(3)
        
        # Read the CSV output line
        measurement_data = None
        timeout = 10
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            if self.ser.in_waiting:
                line = self.ser.readline().decode('utf-8', errors='ignore').strip()
                
                # Look for CSV data line (contains commas and numbers)
                if ',' in line and not line.startswith('CSV'):
                    try:
                        parts = line.split(',')
                        if len(parts) >= 6:
                            # Parse: timestamp,raw_adc,known_weight,2pt,3pt,piecewise
                            timestamp = int(parts[0])
                            raw_adc = int(parts[1])
                            known = float(parts[2]) if parts[2] else known_weight
                            weight_2pt = float(parts[3])
                            weight_3pt = float(parts[4])
                            weight_pw = float(parts[5])
                            
                            measurement_data = {
                                'timestamp': timestamp,
                                'raw_adc': raw_adc,
                                'known_weight': known,
                                'weight_2pt': weight_2pt,
                                'weight_3pt': weight_3pt,
                                'weight_piecewise': weight_pw,
                                'error_2pt': weight_2pt - known,
                                'error_3pt': weight_3pt - known,
                                'error_piecewise': weight_pw - known
                            }
                            break
                    except (ValueError, IndexError) as e:
                        print(f"  Warning: Could not parse line: {line}")
                        continue
        
        if measurement_data:
            print("✓ Measurement complete!")
            print(f"  2-Point:   {measurement_data['weight_2pt']:.2f}g (error: {measurement_data['error_2pt']:+.2f}g)")
            print(f"  3-Point:   {measurement_data['weight_3pt']:.2f}g (error: {measurement_data['error_3pt']:+.2f}g)")
            print(f"  Piecewise: {measurement_data['weight_piecewise']:.2f}g (error: {measurement_data['error_piecewise']:+.2f}g)")
            return measurement_data
        else:
            print("✗ ERROR: Could not get measurement data!")
            return None
    
    def setup_csv_file(self, filename=None):
        """Setup CSV file for logging"""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"calibration_comparison_{timestamp}.csv"
        
        self.csv_file = open(filename, 'w', newline='')
        self.csv_writer = csv.writer(self.csv_file)
        
        # Write header - separate columns for each method
        self.csv_writer.writerow([
            'timestamp',
            'raw_adc',
            'expected_weight_g',
            'measured_2pt_g',
            'error_2pt_g',
            'measured_3pt_g',
            'error_3pt_g',
            'measured_piecewise_g',
            'error_piecewise_g'
        ])
        
        print(f"\n✓ CSV file created: {filename}")
        return filename
    
    def log_measurement(self, data):
        """Log measurement data to CSV"""
        if self.csv_writer and data:
            self.csv_writer.writerow([
                data['timestamp'],
                data['raw_adc'],
                data['known_weight'],
                data['weight_2pt'],
                data['error_2pt'],
                data['weight_3pt'],
                data['error_3pt'],
                data['weight_piecewise'],
                data['error_piecewise']
            ])
            self.csv_file.flush()  # Ensure data is written immediately
            self.measurements.append(data)
    
    def run_interactive_session(self):
        """Run interactive data collection session"""
        print("\n" + "="*50)
        print("CALIBRATION DATA COLLECTION SESSION")
        print("="*50)
        
        # Setup CSV file
        filename = self.setup_csv_file()
        
        # Enable CSV mode on device
        self.enable_csv_mode()
        
        # Ask if user wants to tare
        tare = input("\nDo you want to tare the scale? (y/n): ").lower()
        if tare == 'y':
            self.tare_scale()
        
        print("\n" + "="*50)
        print("DATA COLLECTION")
        print("="*50)
        print("You will be prompted to enter known weights.")
        print("Place the weight on the scale before confirming.")
        print("Enter '0' or 'q' to finish collection.")
        print("="*50)
        
        measurement_num = 1
        
        while True:
            print(f"\n--- Measurement {measurement_num} ---")
            weight_input = input("Enter known weight in grams (0 to quit): ")
            
            if weight_input.lower() == 'q' or weight_input == '0':
                break
            
            try:
                known_weight = float(weight_input)
                if known_weight <= 0:
                    print("Please enter a positive weight value.")
                    continue
                
                input(f"Place {known_weight}g weight on scale and press ENTER...")
                
                # Take measurement
                data = self.measure_weight(known_weight)
                
                if data:
                    self.log_measurement(data)
                    print(f"✓ Logged to {filename}")
                    measurement_num += 1
                else:
                    print("✗ Measurement failed, not logged")
                    retry = input("Retry this measurement? (y/n): ")
                    if retry.lower() != 'y':
                        measurement_num += 1
                
            except ValueError:
                print("ERROR: Invalid weight value!")
        
        print("\n" + "="*50)
        print("COLLECTION COMPLETE")
        print("="*50)
        print(f"Total measurements: {len(self.measurements)}")
        print(f"Data saved to: {filename}")
        self.print_summary()
    
    def print_summary(self):
        """Print summary statistics"""
        if not self.measurements:
            return
        
        print("\n" + "="*50)
        print("SUMMARY STATISTICS")
        print("="*50)
        
        methods = ['2pt', '3pt', 'piecewise']
        
        for method in methods:
            errors = [m[f'error_{method}'] for m in self.measurements]
            abs_errors = [abs(e) for e in errors]
            
            avg_error = sum(errors) / len(errors)
            avg_abs_error = sum(abs_errors) / len(abs_errors)
            max_error = max(abs_errors)
            
            print(f"\n{method.upper()} Method:")
            print(f"  Average error:      {avg_error:+.2f}g")
            print(f"  Average |error|:    {avg_abs_error:.2f}g")
            print(f"  Maximum |error|:    {max_error:.2f}g")
    
    def close(self):
        """Clean up resources"""
        if self.csv_file:
            self.csv_file.close()
        if self.ser and self.ser.is_open:
            self.ser.close()
        print("\n✓ Connection closed")

def main():
    print("="*50)
    print("STM32 LOAD CELL CALIBRATION DATA COLLECTOR")
    print("="*50)
    
    collector = CalibrationCollector()
    
    try:
        if not collector.connect():
            sys.exit(1)
        
        collector.run_interactive_session()
        
    except KeyboardInterrupt:
        print("\n\nInterrupted by user")
    except Exception as e:
        print(f"\nERROR: {e}")
    finally:
        collector.close()

if __name__ == "__main__":
    main()