"""
Dual DHT22 Temperature Test Logger
Captures serial data for both sensors and creates CSV for analysis
Allows user to enter target temperature before starting collection
"""

import serial
import csv
import datetime
import sys
import pandas as pd
import threading
from pathlib import Path

# ============================================================================
# CONFIGURATION
# ============================================================================
SERIAL_PORT = 'COM5'  # Change to your port
BAUD_RATE = 115200
OUTPUT_FILE = 'dual_dht22_test_data.csv'

# ============================================================================
# SERIAL LOGGER CLASS
# ============================================================================
class DualDHT22Logger:
    def __init__(self, port, baud, output_file):
        self.port = port
        self.baud = baud
        self.output_file = output_file
        self.csv_file = None
        self.csv_writer = None
        self.ser = None
        self.data_count = 0
        self.running = True
        
    def start(self):
        print("=" * 70)
        print("Dual DHT22 Temperature Test Logger")
        print("=" * 70)
        print(f"Port: {self.port}")
        print(f"Baud: {self.baud}")
        print(f"Output: {self.output_file}")
        print("=" * 70)
        print()
        
        try:
            # Open serial port first
            self.ser = serial.Serial(self.port, self.baud, timeout=1)
            print(f"✓ Connected to {self.port}\n")
            
            # Wait for STM32 to boot
            print("Waiting for STM32 to initialize...")
            for _ in range(3):
                if self.ser.in_waiting > 0:
                    line = self.ser.readline().decode('utf-8', errors='ignore').strip()
                    if line:
                        print(f"  {line}")
            
            print()
            
            # Get target temperature from user
            target_temp = self.get_target_temperature()
            
            if target_temp is None:
                print("No target temperature entered. Exiting.")
                return
            
            # Open CSV file
            self.csv_file = open(self.output_file, 'w', newline='')
            self.csv_writer = csv.writer(self.csv_file)
            
            # Write header
            self.csv_writer.writerow([
                'timestamp',
                'reading_count',
                'temp_inside_C',
                'humidity_inside_RH',
                'temp_outside_C',
                'humidity_outside_RH',
                'elapsed_ms',
                'target_temp_C',
                'inside_reached',
                'outside_reached',
                'raw_line'
            ])
            self.csv_file.flush()
            
            print(f"\n✓ CSV file created: {self.output_file}")
            print(f"✓ Target temperature: {target_temp}°C")
            print()
            
            # Send target temperature to STM32
            self.send_target_temperature(target_temp)
            
            # Start input thread for additional commands
            input_thread = threading.Thread(target=self.input_handler, daemon=True)
            input_thread.start()
            
            print("\nLogging started. Press Ctrl+C to stop")
            print("Commands: RESET, STOP, or enter new target temperature")
            print("=" * 70)
            print()
            
            self.run()
            
        except serial.SerialException as e:
            print(f"\n✗ Serial port error: {e}")
            print("\nAvailable ports:")
            try:
                from serial.tools import list_ports
                for port in list_ports.comports():
                    print(f"  - {port.device}: {port.description}")
            except:
                pass
        
        except KeyboardInterrupt:
            print(f"\n\n✓ Stopped. Logged {self.data_count} data points to {self.output_file}")
            self.analyze_data()
        
        finally:
            self.running = False
            if self.csv_file:
                self.csv_file.close()
            if self.ser and self.ser.is_open:
                self.ser.close()
    
    def get_target_temperature(self):
        """Get target temperature from user before starting"""
        print("=" * 70)
        print("ENTER TARGET TEMPERATURE")
        print("=" * 70)
        print()
        print("Instructions:")
        print("  1. Check your benchmark sensor temperature")
        print("  2. Enter that temperature below")
        print("  3. Data logging will start automatically")
        print()
        
        while True:
            try:
                temp_str = input("Enter target temperature (°C) or 'quit' to exit: ").strip()
                
                if temp_str.lower() in ['quit', 'exit', 'q']:
                    return None
                
                temp = float(temp_str)
                
                if temp < 0 or temp > 100:
                    print("⚠ Temperature must be between 0-100°C. Try again.")
                    continue
                
                # Confirm
                confirm = input(f"\nConfirm target temperature: {temp}°C? (y/n): ").strip().lower()
                if confirm in ['y', 'yes']:
                    return temp
                else:
                    print("Let's try again.\n")
                    
            except ValueError:
                print("⚠ Invalid input. Please enter a number. Try again.\n")
    
    def send_target_temperature(self, temp):
        """Send target temperature to STM32"""
        cmd = f"{temp}\n"
        self.ser.write(cmd.encode())
        self.ser.flush()
        print(f"→ Sent target temperature to STM32: {temp}°C")
        
        # Wait for acknowledgment
        import time
        time.sleep(0.5)
        while self.ser.in_waiting > 0:
            line = self.ser.readline().decode('utf-8', errors='ignore').strip()
            if line:
                print(f"← {line}")
    
    def input_handler(self):
        """Handle user input during logging"""
        while self.running:
            try:
                user_input = input()
                if user_input.strip():
                    # Send to STM32
                    self.ser.write(f"{user_input}\n".encode())
                    self.ser.flush()
            except:
                break
    
    def run(self):
        """Main logging loop"""
        while True:
            # Read from serial
            if self.ser.in_waiting > 0:
                line = self.ser.readline().decode('utf-8', errors='ignore').strip()
                
                if line:
                    timestamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]
                    
                    # Parse line
                    if line.startswith("DATA,"):
                        self.parse_data_line(line, timestamp)
                    elif line.startswith("STATUS,"):
                        print(f"[{timestamp}] {line}")
                        self.csv_writer.writerow([timestamp, '', '', '', '', '', '', '', '', '', line])
                    elif line.startswith("TARGET_REACHED,"):
                        self.parse_target_reached(line, timestamp)
                    elif line.startswith("ERROR,"):
                        print(f"[{timestamp}] ⚠ {line}")
                        self.csv_writer.writerow([timestamp, '', '', '', '', '', '', '', '', '', line])
                    else:
                        print(f"[{timestamp}] {line}")
                        self.csv_writer.writerow([timestamp, '', '', '', '', '', '', '', '', '', line])
                    
                    self.csv_file.flush()
    
    def parse_data_line(self, line, timestamp):
        """Parse DATA line: DATA,count,temp_in,hum_in,temp_out,hum_out,elapsed_ms,target,in_reached,out_reached"""
        try:
            parts = line.split(',')
            if len(parts) >= 10:
                count = int(parts[1])
                temp_in = float(parts[2])
                hum_in = float(parts[3])
                temp_out = float(parts[4])
                hum_out = float(parts[5])
                elapsed = int(parts[6])
                target = float(parts[7])
                in_reached = int(parts[8])
                out_reached = int(parts[9])
                
                self.csv_writer.writerow([
                    timestamp,
                    count,
                    temp_in,
                    hum_in,
                    temp_out,
                    hum_out,
                    elapsed,
                    target,
                    in_reached,
                    out_reached,
                    line
                ])
                
                self.data_count += 1
                
                # Print every 10 readings
                if count % 10 == 0:
                    print(f"[{timestamp}] Reading #{count}:")
                    print(f"  INSIDE:  {temp_in:6.2f}°C, {hum_in:5.1f}% RH", end='')
                    if in_reached:
                        print(" ✓", end='')
                    print()
                    print(f"  OUTSIDE: {temp_out:6.2f}°C, {hum_out:5.1f}% RH", end='')
                    if out_reached:
                        print(" ✓", end='')
                    print()
                    if target > 0:
                        print(f"  Target: {target:.2f}°C | Elapsed: {elapsed/1000:.1f}s")
                    print()
        
        except (ValueError, IndexError) as e:
            print(f"Parse error: {e} | Line: {line}")
    
    def parse_target_reached(self, line, timestamp):
        """Parse TARGET_REACHED line: TARGET_REACHED,SENSOR,response_time_ms,temp,hum,elapsed"""
        try:
            parts = line.split(',')
            if len(parts) >= 6:
                sensor = parts[1]  # INSIDE or OUTSIDE
                response_time_ms = int(parts[2])
                temp = float(parts[3])
                hum = float(parts[4])
                
                response_time_s = response_time_ms / 1000.0
                
                print(f"\n{'='*70}")
                print(f"🎯 TARGET REACHED - {sensor} SENSOR!")
                print(f"Response Time: {response_time_s:.2f} seconds ({response_time_ms} ms)")
                print(f"Final Temperature: {temp:.2f}°C")
                print(f"Humidity: {hum:.1f}% RH")
                print(f"{'='*70}\n")
                
                # Log as special entry
                self.csv_writer.writerow([
                    timestamp,
                    '',
                    temp if sensor == 'INSIDE' else '',
                    hum if sensor == 'INSIDE' else '',
                    temp if sensor == 'OUTSIDE' else '',
                    hum if sensor == 'OUTSIDE' else '',
                    response_time_ms,
                    '',
                    1 if sensor == 'INSIDE' else 0,
                    1 if sensor == 'OUTSIDE' else 0,
                    line
                ])
        
        except (ValueError, IndexError) as e:
            print(f"Parse error: {e} | Line: {line}")
    
    def analyze_data(self):
        """Quick analysis after logging stops"""
        print("\nGenerating quick analysis...")
        
        try:
            df = pd.read_csv(self.output_file)
            
            # Filter only data rows
            df_data = df[df['reading_count'].notna()].copy()
            
            if len(df_data) == 0:
                print("No data to analyze")
                return
            
            print(f"\n{'='*70}")
            print("QUICK STATISTICS")
            print(f"{'='*70}")
            print(f"Total readings: {len(df_data)}")
            
            print("\nINSIDE SENSOR:")
            print(f"  Temperature range: {df_data['temp_inside_C'].min():.2f}°C - {df_data['temp_inside_C'].max():.2f}°C")
            print(f"  Average: {df_data['temp_inside_C'].mean():.2f}°C")
            print(f"  Std dev: {df_data['temp_inside_C'].std():.2f}°C")
            
            print("\nOUTSIDE SENSOR:")
            print(f"  Temperature range: {df_data['temp_outside_C'].min():.2f}°C - {df_data['temp_outside_C'].max():.2f}°C")
            print(f"  Average: {df_data['temp_outside_C'].mean():.2f}°C")
            print(f"  Std dev: {df_data['temp_outside_C'].std():.2f}°C")
            
            # Temperature difference between sensors
            df_data['temp_diff'] = abs(df_data['temp_inside_C'] - df_data['temp_outside_C'])
            print(f"\nDifference between sensors:")
            print(f"  Average: {df_data['temp_diff'].mean():.2f}°C")
            print(f"  Max: {df_data['temp_diff'].max():.2f}°C")
            
            # Check if target was set
            if df_data['target_temp_C'].max() > 0:
                target = df_data['target_temp_C'].max()
                inside_reached = df_data['inside_reached'].max() == 1
                outside_reached = df_data['outside_reached'].max() == 1
                
                print(f"\nTarget temperature: {target:.2f}°C")
                print(f"  INSIDE sensor reached: {'YES' if inside_reached else 'NO'}")
                print(f"  OUTSIDE sensor reached: {'YES' if outside_reached else 'NO'}")
                
                # Find response times
                if inside_reached or outside_reached:
                    print("\nResponse times:")
                    if inside_reached:
                        inside_rows = df_data[(df_data['inside_reached'] == 1) & (df_data['elapsed_ms'] > 0)]
                        if len(inside_rows) > 0:
                            first_reach = inside_rows.iloc[0]
                            print(f"  INSIDE: {first_reach['elapsed_ms']/1000:.2f} seconds")
                    
                    if outside_reached:
                        outside_rows = df_data[(df_data['outside_reached'] == 1) & (df_data['elapsed_ms'] > 0)]
                        if len(outside_rows) > 0:
                            first_reach = outside_rows.iloc[0]
                            print(f"  OUTSIDE: {first_reach['elapsed_ms']/1000:.2f} seconds")
            
            print(f"{'='*70}\n")
            
        except Exception as e:
            print(f"Analysis error: {e}")

# ============================================================================
# MAIN
# ============================================================================
def main():
    logger = DualDHT22Logger(SERIAL_PORT, BAUD_RATE, OUTPUT_FILE)
    logger.start()

if __name__ == "__main__":
    main()
