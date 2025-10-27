/*
 * ============================================================================
 *  LOAD CELL SCALE - VERSION 2: MEDIAN FILTER ONLY
 * ============================================================================
 *  Only median filtering applied - removes outliers/spikes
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

// DISPLAY CONFIGURATION
const unsigned long DISPLAY_INTERVAL = 250;

// GLOBAL VARIABLES
HX711 scale;
float current_weight = 0.0;
float tare_offset = 0.0;
unsigned long last_display_time = 0;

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
  
  // MEDIAN FILTER ONLY
  long median_adc = median_filter(raw_readings, valid_samples);
  float raw_weight = adc_to_weight(median_adc);
  
  return raw_weight - tare_offset;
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
  Serial.println("  LOAD CELL - MEDIAN FILTER ONLY (VERSION 2)");
  Serial.println("====================================================");
  Serial.print("  Median window: ");
  Serial.println(SAMPLES_PER_READING);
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