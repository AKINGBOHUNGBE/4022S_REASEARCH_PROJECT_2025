/*
 * ============================================================================
 *  DUAL DHT22 TEMPERATURE ACCURACY & RESPONSE TIME TEST
 *  Continuously reads both DHT22 sensors and compares to benchmark
 *  Tracks response time to reach target temperature
 * ============================================================================
 */

#include <DHT.h>

// ============================================================================
// DHT22 CONFIGURATION
// ============================================================================
#define DHT_INSIDE_PIN   PA8
#define DHT_OUTSIDE_PIN  PB6
#define DHTTYPE          DHT22

DHT dhtInside(DHT_INSIDE_PIN, DHTTYPE);
DHT dhtOutside(DHT_OUTSIDE_PIN, DHTTYPE);

// ============================================================================
// TEST CONFIGURATION
// ============================================================================
#define READING_INTERVAL  1000  // Read every 1 second

// ============================================================================
// GLOBAL STATE
// ============================================================================
unsigned long last_reading_time = 0;
unsigned long test_start_time = 0;
unsigned long inside_reached_time = 0;
unsigned long outside_reached_time = 0;
bool test_active = false;
bool inside_target_reached = false;
bool outside_target_reached = false;
float target_temperature = 0.0;
float temperature_tolerance = 0.2;  // ±0.5°C tolerance
uint32_t reading_count = 0;

// ============================================================================
// READ BOTH DHT22 SENSORS
// ============================================================================
void read_dht_sensors() {
  float temp_inside = dhtInside.readTemperature();
  float hum_inside = dhtInside.readHumidity();
  float temp_outside = dhtOutside.readTemperature();
  float hum_outside = dhtOutside.readHumidity();
  
  // Check for read errors
  bool inside_valid = !isnan(temp_inside) && !isnan(hum_inside);
  bool outside_valid = !isnan(temp_outside) && !isnan(hum_outside);
  
  if (!inside_valid || !outside_valid) {
    Serial.print("ERROR,");
    if (!inside_valid) Serial.print("INSIDE sensor failed,");
    if (!outside_valid) Serial.print("OUTSIDE sensor failed,");
    Serial.println();
    return;
  }
  
  reading_count++;
  unsigned long elapsed = 0;
  
  if (test_active) {
    elapsed = millis() - test_start_time;
    
    // Check if INSIDE sensor reached target
    if (!inside_target_reached) {
      if (abs(temp_inside - target_temperature) <= temperature_tolerance) {
        inside_target_reached = true;
        inside_reached_time = millis();
        unsigned long response_time = inside_reached_time - test_start_time;
        
        Serial.print("TARGET_REACHED,INSIDE,");
        Serial.print(response_time);
        Serial.print(",");
        Serial.print(temp_inside, 2);
        Serial.print(",");
        Serial.print(hum_inside, 2);
        Serial.print(",");
        Serial.println(elapsed);
      }
    }
    
    // Check if OUTSIDE sensor reached target
    if (!outside_target_reached) {
      if (abs(temp_outside - target_temperature) <= temperature_tolerance) {
        outside_target_reached = true;
        outside_reached_time = millis();
        unsigned long response_time = outside_reached_time - test_start_time;
        
        Serial.print("TARGET_REACHED,OUTSIDE,");
        Serial.print(response_time);
        Serial.print(",");
        Serial.print(temp_outside, 2);
        Serial.print(",");
        Serial.print(hum_outside, 2);
        Serial.print(",");
        Serial.println(elapsed);
      }
    }
  }
  
  // Output format: DATA,count,temp_in,hum_in,temp_out,hum_out,elapsed_ms,target,in_reached,out_reached
  Serial.print("DATA,");
  Serial.print(reading_count);
  Serial.print(",");
  Serial.print(temp_inside, 2);
  Serial.print(",");
  Serial.print(hum_inside, 2);
  Serial.print(",");
  Serial.print(temp_outside, 2);
  Serial.print(",");
  Serial.print(hum_outside, 2);
  Serial.print(",");
  Serial.print(elapsed);
  Serial.print(",");
  Serial.print(target_temperature, 2);
  Serial.print(",");
  Serial.print(inside_target_reached ? 1 : 0);
  Serial.print(",");
  Serial.println(outside_target_reached ? 1 : 0);
}

// ============================================================================
// PROCESS SERIAL COMMANDS
// ============================================================================
void process_serial_command() {
  if (Serial.available() > 0) {
    String input = Serial.readStringUntil('\n');
    input.trim();
    
    if (input.length() == 0) return;
    
    // Check for commands
    if (input.equalsIgnoreCase("RESET")) {
      // Reset test
      test_active = false;
      inside_target_reached = false;
      outside_target_reached = false;
      reading_count = 0;
      target_temperature = 0.0;
      Serial.println("STATUS,Test reset");
      
    } else if (input.equalsIgnoreCase("STOP")) {
      // Stop current test
      test_active = false;
      Serial.println("STATUS,Test stopped");
      
    } else {
      // Try to parse as temperature value
      float temp_value = input.toFloat();
      
      if (temp_value > 0 && temp_value < 100) {
        // Start new test
        target_temperature = temp_value;
        test_active = true;
        inside_target_reached = false;
        outside_target_reached = false;
        test_start_time = millis();
        reading_count = 0;
        
        Serial.print("STATUS,Test started - Target: ");
        Serial.print(target_temperature, 2);
        Serial.println("°C");
        
      } else {
        Serial.println("ERROR,Invalid temperature. Enter value between 0-100");
      }
    }
  }
}

// ============================================================================
// SETUP
// ============================================================================
void setup() {
  Serial.begin(115200);
  delay(2000);
  
  Serial.println("\n╔════════════════════════════════════════════╗");
  Serial.println("║  DUAL DHT22 TEMPERATURE TEST              ║");
  Serial.println("║  Accuracy & Response Time Measurement     ║");
  Serial.println("╚════════════════════════════════════════════╝");
  Serial.println();
  Serial.println("Testing:");
  Serial.println("  - INSIDE sensor (PA8)");
  Serial.println("  - OUTSIDE sensor (PB6)");
  Serial.println();
  Serial.println("Commands:");
  Serial.println("  - Enter target temperature (e.g., 25.5)");
  Serial.println("  - RESET: Reset test");
  Serial.println("  - STOP: Stop current test");
  Serial.println();
  Serial.println("Output format:");
  Serial.println("  DATA,count,temp_in,hum_in,temp_out,hum_out,elapsed_ms,target,in_reached,out_reached");
  Serial.println();
  
  dhtInside.begin();
  dhtOutside.begin();
  delay(2000);
  
  Serial.println("STATUS,Both DHT22 sensors initialized");
  Serial.println("STATUS,Ready - enter target temperature");
  Serial.println();
}

// ============================================================================
// LOOP
// ============================================================================
void loop() {
  // Process serial input
  process_serial_command();
  
  // Read sensors at interval
  if (millis() - last_reading_time >= READING_INTERVAL) {
    last_reading_time = millis();
    read_dht_sensors();
  }
  
  delay(10);
}