/*
 * ============================================================================
 *  SIMPLE LOAD CELL SCALE - For Data Collection
 * ============================================================================
 *  
 *  Features:
 *    - Continuous weight output (no filters)
 *    - Dual calibration support (2-point and 3-point)
 *    - Simple tare function
 *    - Raw weight readings for easy data collection
 *  
 *  Hardware:
 *    HX711 DT  -> PA11
 *    HX711 SCK -> PA12
 *    HX711 VCC -> 3.3V
 *    HX711 GND -> GND
 *  
 * ============================================================================
 */

#include "HX711.h"

// ============================================================================
// PIN CONFIGURATION
// ============================================================================
#define HX711_DOUT  PA11
#define HX711_SCK   PA12

// ============================================================================
// CALIBRATION PARAMETERS
// ============================================================================

// 2-POINT CALIBRATION
const float CALIB_SLOPE_2PT  = 0.03920244;  // g per ADC count
const float CALIB_OFFSET_2PT = 127731.96;      // ADC at 0g

// 3-POINT CALIBRATION
const float CALIB_SLOPE_3PT  = 0.03919674;  // g per ADC count
const float CALIB_OFFSET_3PT = 128726.51;      // ADC at 0g

// SELECT CALIBRATION METHOD (set to true for 3-point, false for 2-point)
#define USE_3PT_CALIBRATION true

// ============================================================================
// CONFIGURATION
// ============================================================================
const unsigned long READ_INTERVAL = 200;  // Output weight every 200ms (5 Hz)

// ============================================================================
// GLOBAL VARIABLES
// ============================================================================
HX711 scale;
float tare_offset = 0.0;
unsigned long last_read_time = 0;

// ============================================================================
// FUNCTIONS
// ============================================================================

float adc_to_weight(long raw_adc) {
  #if USE_3PT_CALIBRATION
    return CALIB_SLOPE_3PT * (raw_adc - CALIB_OFFSET_3PT);
  #else
    return CALIB_SLOPE_2PT * (raw_adc - CALIB_OFFSET_2PT);
  #endif
}

void tare_scale() {
  Serial.println("\n>>> TARING SCALE <<<");
  Serial.println(">>> Remove all weight from scale!");
  
  delay(2000);
  
  Serial.println(">>> Measuring zero point...");
  
  // Take multiple readings for accuracy
  float sum = 0;
  int count = 0;
  
  for (int i = 0; i < 20; i++) {
    if (scale.wait_ready_timeout(200)) {
      long raw_adc = scale.read();
      sum += adc_to_weight(raw_adc);
      count++;
    }
    delay(50);
  }
  
  if (count > 0) {
    tare_offset = sum / count;
    Serial.print("[OK] Tare complete! Zero point: ");
    Serial.print(tare_offset, 2);
    Serial.println("g\n");
  } else {
    Serial.println("[ERROR] Tare failed\n");
  }
}

// ============================================================================
// SETUP
// ============================================================================

void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 3000) { delay(10); }
  
  Serial.println("\n\n");
  Serial.println("====================================================");
  Serial.println("  SIMPLE LOAD CELL SCALE - Data Collection Mode");
  Serial.println("====================================================");
  
  #if USE_3PT_CALIBRATION
    Serial.println("  Calibration: 3-Point");
    Serial.print("  Slope:  ");
    Serial.println(CALIB_SLOPE_3PT, 8);
    Serial.print("  Offset: ");
    Serial.println(CALIB_OFFSET_3PT, 2);
  #else
    Serial.println("  Calibration: 2-Point");
    Serial.print("  Slope:  ");
    Serial.println(CALIB_SLOPE_2PT, 8);
    Serial.print("  Offset: ");
    Serial.println(CALIB_OFFSET_2PT, 2);
  #endif
  
  Serial.println("====================================================\n");
  
  // Initialize HX711
  Serial.println("Initializing HX711...");
  scale.begin(HX711_DOUT, HX711_SCK);
  
  if (!scale.is_ready()) {
    Serial.println("[ERROR] HX711 not detected!");
    Serial.println("  Check wiring:");
    Serial.println("    DT  -> PA11");
    Serial.println("    SCK -> PA12");
    Serial.println("    VCC -> 3.3V");
    Serial.println("    GND -> GND");
    while(1) { 
      delay(1000);
      Serial.println("  [Waiting for HX711...]");
    }
  }
  
  Serial.println("[OK] HX711 initialized");
  
  // Stabilization period
  Serial.println("\nStabilizing sensor (3 seconds)...");
  for (int i = 3; i > 0; i--) {
    Serial.print(i);
    Serial.print("... ");
    delay(1000);
  }
  Serial.println("Ready!\n");
  
  // Auto-tare
  tare_scale();
  
  Serial.println("Commands:");
  Serial.println("  t - Tare (zero) the scale");
  Serial.println("\nContinuously outputting weight readings...\n");
}

// ============================================================================
// MAIN LOOP
// ============================================================================

void loop() {
  // Check for tare command
  if (Serial.available()) {
    char cmd = Serial.read();
    if (cmd == 't' || cmd == 'T') {
      tare_scale();
    }
  }
  
  // Read and output weight at regular intervals
  unsigned long current_time = millis();
  
  if (current_time - last_read_time >= READ_INTERVAL) {
    last_read_time = current_time;
    
    if (scale.is_ready()) {
      // Read raw ADC
      long raw_adc = scale.read();
      
      // Convert to weight
      float raw_weight = adc_to_weight(raw_adc);
      
      // Apply tare
      float weight = raw_weight - tare_offset;
      
      // Output in consistent format for Python script
      Serial.print("Weight: ");
      Serial.print(weight, 1);
      Serial.println(" g");
    }
  }
  
  delay(10);  // Small delay
}

// ============================================================================
// END OF FIRMWARE
// ============================================================================