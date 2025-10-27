/*
 * ============================================================================
 *  LOAD CELL SCALE - VERSION 4: BOTH FILTERS
 * ============================================================================
 *  Median + Moving Average filtering applied
 */

#include "HX711.h"

// PIN CONFIGURATION
#define HX711_DOUT  PA11
#define HX711_SCK   PA12

// CALIBRATION (2-point)
const float CALIB_SLOPE  = 0.03920244;
const float CALIB_OFFSET = 127731.96;

// FILTER CONFIGURATION
const int SAMPLES_PER_READING = 20;  // Median filter window
const int MOVING_AVG_SIZE = 10;      // Moving average window

// DISPLAY CONFIGURATION
const unsigned long DISPLAY_INTERVAL = 250;

// GLOBAL VARIABLES
HX711 scale;
float current_weight = 0.0;
float tare_offset = 0.0;
unsigned long last_display_time = 0;

// Moving average buffer
float moving_avg_buffer[MOVING_AVG_SIZE];
int moving_avg_index = 0;
bool moving_avg_filled = false;

// ============================================================================
// FUNCTIONS
// ============================================================================

float adc_to_weight(long raw_adc) {
  return CALIB_SLOPE * (raw_adc - CALIB_OFFSET);
}

long median_filter(long readings[], int count) {
  // Bubble sort
  for (int i = 0; i < count - 1; i++) {
    for (int j = 0; j < count - i - 1; j++) {
      if (readings[j] > readings[j + 1]) {
        long temp = readings[j];
        readings[j] = readings[j + 1];
        readings[j + 1] = temp;
      }
    }
  }
  return readings[count / 2];
}

float moving_average(float new_value) {
  moving_avg_buffer[moving_avg_index] = new_value;
  moving_avg_index = (moving_avg_index + 1) % MOVING_AVG_SIZE;
  
  if (moving_avg_index == 0) {
    moving_avg_filled = true;
  }
  
  int count = moving_avg_filled ? MOVING_AVG_SIZE : moving_avg_index;
  if (count == 0) count = 1;
  
  float sum = 0;
  for (int i = 0; i < count; i++) {
    sum += moving_avg_buffer[i];
  }
  
  return sum / count;
}

float get_weight() {
  if (!scale.is_ready()) {
    return current_weight;
  }
  
  // Collect multiple samples
  long raw_readings[SAMPLES_PER_READING];
  int valid_samples = 0;
  
  for (int i = 0; i < SAMPLES_PER_READING; i++) {
    if (scale.wait_ready_timeout(100)) {
      raw_readings[valid_samples] = scale.read();
      valid_samples++;
    }
  }
  
  if (valid_samples < SAMPLES_PER_READING / 2) {
    return current_weight;
  }
  
  // STEP 1: MEDIAN FILTER
  long median_adc = median_filter(raw_readings, valid_samples);
  float raw_weight = adc_to_weight(median_adc);
  float tared_weight = raw_weight - tare_offset;
  
  // STEP 2: MOVING AVERAGE
  float filtered_weight = moving_average(tared_weight);
  
  return filtered_weight;
}

void tare_scale() {
  Serial.println("\n>>> TARING <<<");
  delay(1000);
  
  float sum = 0;
  int count = 0;
  for (int i = 0; i < 20; i++) {
    if (scale.wait_ready_timeout(200)) {
      sum += adc_to_weight(scale.read());
      count++;
    }
    delay(50);
  }
  
  if (count > 0) {
    tare_offset = sum / count;
    current_weight = 0.0;
    
    // Reset moving average buffer
    moving_avg_index = 0;
    moving_avg_filled = false;
    for (int i = 0; i < MOVING_AVG_SIZE; i++) {
      moving_avg_buffer[i] = 0.0;
    }
    
    Serial.print("[OK] Tared at ");
    Serial.print(tare_offset, 2);
    Serial.println("g\n");
  }
}

void display_weight(float weight) {
  unsigned long current_time = millis();
  if (current_time - last_display_time < DISPLAY_INTERVAL) return;
  last_display_time = current_time;
  
  Serial.print("Weight: ");
  Serial.print(weight, 1);
  Serial.println(" g");
}

// ============================================================================
// SETUP
// ============================================================================

void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 3000) { delay(10); }
  
  Serial.println("\n====================================================");
  Serial.println("  LOAD CELL - BOTH FILTERS (VERSION 4)");
  Serial.println("====================================================");
  Serial.print("  Median window: ");
  Serial.println(SAMPLES_PER_READING);
  Serial.print("  Moving avg window: ");
  Serial.println(MOVING_AVG_SIZE);
  Serial.println("====================================================\n");
  
  scale.begin(HX711_DOUT, HX711_SCK);
  
  if (!scale.is_ready()) {
    Serial.println("[ERROR] HX711 not detected!");
    while(1) { delay(1000); }
  }
  
  Serial.println("[OK] HX711 ready");
  delay(2000);
  
  tare_scale();
  Serial.println("Commands: t=tare, w=show weight\n");
}

// ============================================================================
// LOOP
// ============================================================================

void loop() {
  if (Serial.available()) {
    char cmd = Serial.read();
    if (cmd == 't' || cmd == 'T') tare_scale();
    if (cmd == 'w' || cmd == 'W') display_weight(current_weight);
  }
  
  current_weight = get_weight();
  display_weight(current_weight);
  delay(50);
}