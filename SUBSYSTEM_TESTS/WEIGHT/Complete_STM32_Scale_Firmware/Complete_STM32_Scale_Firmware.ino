/*
 * ============================================================================
 *  PRECISION LOAD CELL SCALE - STM32WL55 + HX711
 * ============================================================================
 *  
 *  Features:
 *    - Dual calibration support (2-point and 3-point)
 *    - Multi-sample averaging for noise reduction
 *    - Automatic tare/zero function
 *    - Stability detection
 *    - Moving average filter
 *    - Serial commands for control
 *    - Weight units: grams and kilograms
 *  
 *  Hardware:
 *    HX711 DT  -> PA11
 *    HX711 SCK -> PA12
 *    HX711 VCC -> 3.3V
 *    HX711 GND -> GND
 *  
 *  Author: Auto-generated calibration tool
 * ============================================================================
 */

#include "HX711.h"

// ============================================================================
// PIN CONFIGURATION
// ============================================================================
#define HX711_DOUT  PA11
#define HX711_SCK   PA12

// ============================================================================
// CALIBRATION PARAMETERS - PASTE YOUR VALUES HERE FROM ANALYSIS
// ============================================================================

// 2-POINT CALIBRATION
const float CALIB_SLOPE_2PT  = 0.06810000;  // UPDATE THIS with your value
const float CALIB_OFFSET_2PT = 614400.00;   // UPDATE THIS with your value

// 3-POINT CALIBRATION
const float CALIB_SLOPE_3PT  = 0.03925704;  // g per ADC count
const float CALIB_OFFSET_3PT = 127807.50;      // ADC at 0g

// SELECT CALIBRATION METHOD (set to true for 3-point, false for 2-point)
#define USE_3PT_CALIBRATION true

// ============================================================================
// MEASUREMENT CONFIGURATION
// ============================================================================
const int SAMPLES_PER_READING = 20;      // Increased from 10 - more averaging
const float STABILITY_THRESHOLD = 3.0;   // Reduced from 5.0 - tighter stability
const float NOISE_FILTER = 1.0;          // Reduced from 2.0 - catch smaller changes
const int MOVING_AVG_SIZE = 10;          // Increased from 5 - more smoothing
const unsigned long STABILITY_TIME = 1000; // Increased from 500ms - wait longer

// Hysteresis compensation
const float HYSTERESIS_COMPENSATION = 0.98; // Apply 2% compensation for creep
const unsigned long TARE_INTERVAL = 30000;  // Auto-tare every 30 seconds if near zero

// Display configuration
const bool AUTO_TARE_ON_STARTUP = true;
const unsigned long DISPLAY_INTERVAL = 250;

// ============================================================================
// GLOBAL VARIABLES
// ============================================================================
HX711 scale;

// State variables
float current_weight = 0.0;
float tare_offset = 0.0;
float moving_avg_buffer[MOVING_AVG_SIZE];
int moving_avg_index = 0;
bool moving_avg_filled = false;

// Stability tracking
float last_stable_weight = 0.0;
unsigned long last_change_time = 0;
bool weight_is_stable = false;

// Display state
unsigned long last_display_time = 0;
unsigned long last_auto_tare_check = 0;
bool show_raw_adc = false;
bool show_kg = false;
bool auto_zero_drift = true;  // Compensate for zero drift

// ============================================================================
// CALIBRATION FUNCTIONS
// ============================================================================

float adc_to_weight(long raw_adc) {
  #if USE_3PT_CALIBRATION
    return CALIB_SLOPE_3PT * (raw_adc - CALIB_OFFSET_3PT);
  #else
    return CALIB_SLOPE_2PT * (raw_adc - CALIB_OFFSET_2PT);
  #endif
}

// ============================================================================
// FILTERING FUNCTIONS
// ============================================================================

// Median filter to remove outliers
long median_filter(long readings[], int count) {
  // Simple bubble sort
  for (int i = 0; i < count - 1; i++) {
    for (int j = 0; j < count - i - 1; j++) {
      if (readings[j] > readings[j + 1]) {
        long temp = readings[j];
        readings[j] = readings[j + 1];
        readings[j + 1] = temp;
      }
    }
  }
  return readings[count / 2]; // Return middle value
}

float moving_average(float new_value) {
  moving_avg_buffer[moving_avg_index] = new_value;
  moving_avg_index = (moving_avg_index + 1) % MOVING_AVG_SIZE;
  
  if (moving_avg_index == 0) {
    moving_avg_filled = true;
  }
  
  int count = moving_avg_filled ? MOVING_AVG_SIZE : moving_avg_index;
  float sum = 0;
  for (int i = 0; i < count; i++) {
    sum += moving_avg_buffer[i];
  }
  
  return sum / count;
}

float get_averaged_weight() {
  if (!scale.is_ready()) {
    return current_weight; // Return last known value
  }
  
  long raw_readings[SAMPLES_PER_READING];
  int valid_samples = 0;
  
  // Collect multiple samples
  for (int i = 0; i < SAMPLES_PER_READING; i++) {
    if (scale.wait_ready_timeout(100)) {
      raw_readings[valid_samples] = scale.read();
      valid_samples++;
    }
  }
  
  if (valid_samples < SAMPLES_PER_READING / 2) {
    return current_weight; // Not enough valid readings
  }
  
  // Apply median filter to remove outliers
  long median_adc = median_filter(raw_readings, valid_samples);
  
  // Convert to weight
  float raw_weight = adc_to_weight(median_adc);
  
  // Apply tare offset
  float tared_weight = raw_weight - tare_offset;
  
  // Apply hysteresis compensation (helps with creep)
  tared_weight *= HYSTERESIS_COMPENSATION;
  
  // Apply moving average filter
  float filtered_weight = moving_average(tared_weight);
  
  // Apply noise filter (ignore tiny changes)
  if (abs(filtered_weight - current_weight) < NOISE_FILTER) {
    return current_weight;
  }
  
  return filtered_weight;
}

// ============================================================================
// STABILITY DETECTION
// ============================================================================

bool check_stability(float weight) {
  unsigned long current_time = millis();
  
  if (abs(weight - last_stable_weight) > STABILITY_THRESHOLD) {
    // Weight changed significantly
    last_stable_weight = weight;
    last_change_time = current_time;
    weight_is_stable = false;
    return false;
  }
  
  // Check if stable for required time
  if (current_time - last_change_time >= STABILITY_TIME) {
    weight_is_stable = true;
    return true;
  }
  
  return false;
}

// ============================================================================
// AUTO ZERO DRIFT COMPENSATION
// ============================================================================

void check_auto_zero_drift() {
  if (!auto_zero_drift) return;
  
  unsigned long current_time = millis();
  
  // Only check every TARE_INTERVAL
  if (current_time - last_auto_tare_check < TARE_INTERVAL) {
    return;
  }
  last_auto_tare_check = current_time;
  
  // If reading is very small (likely zero drift), compensate
  if (abs(current_weight) < 20.0 && weight_is_stable) {
    tare_offset += current_weight;
    Serial.println("[AUTO-ZERO] Compensating for drift...");
    current_weight = 0.0;
  }
}

// ============================================================================
// TARE (ZERO) FUNCTION
// ============================================================================

void tare_scale() {
  Serial.println("\n>>> TARING SCALE <<<");
  Serial.println(">>> Remove all weight from scale!");
  
  delay(2000);
  
  Serial.println(">>> Measuring zero point...");
  
  // Take multiple readings for accuracy
  float zero_readings[20];
  int valid_readings = 0;
  
  for (int i = 0; i < 20; i++) {
    if (scale.wait_ready_timeout(200)) {
      long raw_adc = scale.read();
      zero_readings[valid_readings] = adc_to_weight(raw_adc);
      valid_readings++;
    }
    delay(50);
  }
  
  if (valid_readings < 10) {
    Serial.println("[ERROR] Not enough readings for tare");
    return;
  }
  
  // Calculate average
  float sum = 0;
  for (int i = 0; i < valid_readings; i++) {
    sum += zero_readings[i];
  }
  tare_offset = sum / valid_readings;
  
  // Reset filters
  moving_avg_index = 0;
  moving_avg_filled = false;
  current_weight = 0.0;
  last_stable_weight = 0.0;
  
  Serial.print("[OK] Tare complete! Zero point: ");
  Serial.print(tare_offset, 2);
  Serial.println("g");
  Serial.println();
}

// ============================================================================
// DISPLAY FUNCTIONS
// ============================================================================

void display_weight(float weight, bool force_update = false) {
  unsigned long current_time = millis();
  
  // Throttle display updates
  if (!force_update && (current_time - last_display_time < DISPLAY_INTERVAL)) {
    return;
  }
  last_display_time = current_time;
  
  // Format weight display
  Serial.print("Weight: ");
  
  if (show_kg) {
    Serial.print(weight / 1000.0, 3);
    Serial.print(" kg");
  } else {
    Serial.print(weight, 1);
    Serial.print(" g");
  }
  
  // Show stability indicator
  if (weight_is_stable) {
    Serial.print(" [STABLE]");
  }
  
  // Show raw ADC if requested
  if (show_raw_adc && scale.is_ready()) {
    long raw = scale.read();
    Serial.print("  [ADC: ");
    Serial.print(raw);
    Serial.print("]");
  }
  
  Serial.println();
}

void print_help() {
  Serial.println("\n==================================================");
  Serial.println("  SCALE COMMANDS");
  Serial.println("==================================================");
  Serial.println("  t - Tare (zero) the scale");
  Serial.println("  r - Toggle raw ADC display");
  Serial.println("  k - Toggle kg/g units");
  Serial.println("  z - Toggle auto-zero drift compensation");
  Serial.println("  s - Show current settings");
  Serial.println("  h - Show this help menu");
  Serial.println("==================================================\n");
}

void print_settings() {
  Serial.println("\n==================================================");
  Serial.println("  CURRENT SETTINGS");
  Serial.println("==================================================");
  
  #if USE_3PT_CALIBRATION
    Serial.println("  Calibration: 3-Point");
    Serial.print("  Slope: ");
    Serial.println(CALIB_SLOPE_3PT, 8);
    Serial.print("  Offset: ");
    Serial.println(CALIB_OFFSET_3PT, 2);
  #else
    Serial.println("  Calibration: 2-Point");
    Serial.print("  Slope: ");
    Serial.println(CALIB_SLOPE_2PT, 8);
    Serial.print("  Offset: ");
    Serial.println(CALIB_OFFSET_2PT, 2);
  #endif
  
  Serial.print("  Samples per reading: ");
  Serial.println(SAMPLES_PER_READING);
  
  Serial.print("  Moving average: ");
  Serial.println(MOVING_AVG_SIZE);
  
  Serial.print("  Noise filter: +/-");
  Serial.print(NOISE_FILTER);
  Serial.println("g");
  
  Serial.print("  Stability threshold: +/-");
  Serial.print(STABILITY_THRESHOLD);
  Serial.println("g");
  
  Serial.print("  Tare offset: ");
  Serial.print(tare_offset, 2);
  Serial.println("g");
  
  Serial.print("  Display units: ");
  Serial.println(show_kg ? "kilograms" : "grams");
  
  Serial.print("  Raw ADC display: ");
  Serial.println(show_raw_adc ? "ON" : "OFF");
  
  Serial.print("  Auto-zero drift: ");
  Serial.println(auto_zero_drift ? "ON" : "OFF");
  
  Serial.println("==================================================\n");
}

// ============================================================================
// SETUP
// ============================================================================

void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 3000) { delay(10); }
  
  Serial.println("\n\n");
  Serial.println("====================================================");
  Serial.println("  PRECISION LOAD CELL SCALE");
  Serial.println("  STM32WL55 + HX711");
  Serial.println("====================================================");
  
  #if USE_3PT_CALIBRATION
    Serial.println("  Calibration: 3-Point");
  #else
    Serial.println("  Calibration: 2-Point");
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
  
  // Auto-tare if enabled
  if (AUTO_TARE_ON_STARTUP) {
    tare_scale();
  }
  
  print_help();
  Serial.println("Reading weights...\n");
}

// ============================================================================
// MAIN LOOP
// ============================================================================

void loop() {
  // Process serial commands
  if (Serial.available()) {
    char cmd = Serial.read();
    
    switch(cmd) {
      case 't':
      case 'T':
        tare_scale();
        break;
        
      case 'r':
      case 'R':
        show_raw_adc = !show_raw_adc;
        Serial.print("Raw ADC display: ");
        Serial.println(show_raw_adc ? "ON" : "OFF");
        break;
        
      case 'k':
      case 'K':
        show_kg = !show_kg;
        Serial.print("Display units: ");
        Serial.println(show_kg ? "kilograms" : "grams");
        break;
        
      case 'z':
      case 'Z':
        auto_zero_drift = !auto_zero_drift;
        Serial.print("Auto-zero drift: ");
        Serial.println(auto_zero_drift ? "ON" : "OFF");
        break;
        
      case 's':
      case 'S':
        print_settings();
        break;
        
      case 'h':
      case 'H':
        print_help();
        break;
    }
  }
  
  // Read and filter weight
  float new_weight = get_averaged_weight();
  
  // Check for significant change
  if (abs(new_weight - current_weight) >= NOISE_FILTER) {
    current_weight = new_weight;
    
    // Check stability
    check_stability(current_weight);
    
    // Display weight
    display_weight(current_weight);
  }
  
  // Check for zero drift and compensate
  check_auto_zero_drift();
  
  delay(50); // Small delay for stability
}

// ============================================================================
// END OF FIRMWARE
// ============================================================================