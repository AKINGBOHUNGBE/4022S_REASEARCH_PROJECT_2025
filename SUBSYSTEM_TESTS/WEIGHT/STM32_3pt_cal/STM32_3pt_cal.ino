/*
 * ============================================================================
 *  STM32WL55 + HX711 - CALIBRATION DATA COLLECTOR
 *  Simple command-based interface with filtering
 *  Python script controls all user interaction
 * ============================================================================
 */

#include "HX711.h"

// Pin definitions
#define HX711_DOUT PA11
#define HX711_SCK  PA12

HX711 scale;

// Calibration settings
const int SAMPLES_PER_WEIGHT = 100;
const int SAMPLE_DELAY = 250;  // 4 Hz sampling

// Filtering parameters
const int MEDIAN_WINDOW = 5;
const int OUTLIER_THRESHOLD = 1000;
const float STABILITY_THRESHOLD = 50.0;

// State
int current_weight = 0;
int sample_count = 0;
bool collecting = false;

// Buffers
long raw_buffer[MEDIAN_WINDOW];
long sample_history[SAMPLES_PER_WEIGHT];
int history_count = 0;

// ============================================================================
// FILTERING FUNCTIONS
// ============================================================================

long median_filter(long readings[], int count) {
  long temp[MEDIAN_WINDOW];
  for (int i = 0; i < count; i++) {
    temp[i] = readings[i];
  }
  
  for (int i = 0; i < count - 1; i++) {
    for (int j = 0; j < count - i - 1; j++) {
      if (temp[j] > temp[j + 1]) {
        long swap = temp[j];
        temp[j] = temp[j + 1];
        temp[j + 1] = swap;
      }
    }
  }
  
  return temp[count / 2];
}

long get_filtered_reading() {
  for (int i = 0; i < MEDIAN_WINDOW; i++) {
    if (scale.wait_ready_timeout(200)) {
      raw_buffer[i] = scale.read();
    } else {
      return -999999;
    }
    delay(10);
  }
  
  long median_val = median_filter(raw_buffer, MEDIAN_WINDOW);
  
  int valid_count = 0;
  long sum = 0;
  for (int i = 0; i < MEDIAN_WINDOW; i++) {
    if (abs(raw_buffer[i] - median_val) < OUTLIER_THRESHOLD) {
      sum += raw_buffer[i];
      valid_count++;
    }
  }
  
  return (valid_count > 0) ? (sum / valid_count) : median_val;
}

float calculate_std_dev(long data[], int count) {
  if (count < 2) return 0.0;
  
  double sum = 0;
  for (int i = 0; i < count; i++) {
    sum += data[i];
  }
  double mean = sum / count;
  
  double variance_sum = 0;
  for (int i = 0; i < count; i++) {
    double diff = data[i] - mean;
    variance_sum += diff * diff;
  }
  
  return sqrt(variance_sum / (count - 1));
}

// ============================================================================
// COMMAND HANDLERS
// ============================================================================

void cmd_test() {
  // Quick stability test (10 samples)
  Serial.println(">>> Running stability test...");
  
  long test_samples[10];
  for (int i = 0; i < 10; i++) {
    test_samples[i] = get_filtered_reading();
    if (test_samples[i] == -999999) {
      Serial.println("ERROR: Sensor timeout");
      return;
    }
    delay(200);
  }
  
  // Calculate stats
  long sum = 0;
  long min_val = test_samples[0];
  long max_val = test_samples[0];
  
  for (int i = 0; i < 10; i++) {
    sum += test_samples[i];
    if (test_samples[i] < min_val) min_val = test_samples[i];
    if (test_samples[i] > max_val) max_val = test_samples[i];
  }
  
  float mean = sum / 10.0;
  float std_dev = calculate_std_dev(test_samples, 10);
  
  Serial.print("Mean ADC: ");
  Serial.println((long)mean);
  Serial.print("Std Dev: ");
  Serial.print(std_dev, 2);
  Serial.println(" counts");
  Serial.print("Range: ");
  Serial.print(max_val - min_val);
  Serial.println(" counts");
  
  if (std_dev < STABILITY_THRESHOLD) {
    Serial.println("Status: STABLE ✓");
  } else {
    Serial.println("Status: UNSTABLE - wait for settling");
  }
}

void cmd_tare() {
  Serial.println(">>> Taring...");
  scale.tare(10);
  Serial.println("✓ Zero point reset");
}

void cmd_ready() {
  // Check if scale is ready and stable
  long readings[5];
  for (int i = 0; i < 5; i++) {
    readings[i] = get_filtered_reading();
    delay(200);
  }
  
  float std_dev = calculate_std_dev(readings, 5);
  
  if (std_dev < STABILITY_THRESHOLD) {
    Serial.println("READY");
  } else {
    Serial.println("NOT_READY");
  }
}

void cmd_collect_weight(int weight) {
  current_weight = weight;
  sample_count = 0;
  history_count = 0;
  collecting = true;
  
  Serial.print(">>> Collecting ");
  Serial.print(SAMPLES_PER_WEIGHT);
  Serial.print(" samples for ");
  Serial.print(weight);
  Serial.println("g");
  
  // CSV header (once per weight)
  if (sample_count == 0) {
    Serial.println("Raw_ADC,Weight_g");
  }
  
  while (sample_count < SAMPLES_PER_WEIGHT) {
    long filtered_reading = get_filtered_reading();
    
    if (filtered_reading == -999999) {
      Serial.println("ERROR: Sensor timeout");
      collecting = false;
      return;
    }
    
    sample_history[history_count++] = filtered_reading;
    
    // Print CSV data
    Serial.print(filtered_reading);
    Serial.print(",");
    Serial.println(current_weight);
    
    sample_count++;
    
    // Progress every 20 samples
    if (sample_count % 20 == 0) {
      Serial.print(">>> Progress: ");
      Serial.print(sample_count);
      Serial.print("/");
      Serial.println(SAMPLES_PER_WEIGHT);
    }
    
    delay(SAMPLE_DELAY);
  }
  
  // Final quality report
  float final_std = calculate_std_dev(sample_history, history_count);
  
  Serial.println(">>> Collection complete");
  Serial.print(">>> Quality (Std Dev): ");
  Serial.print(final_std, 2);
  Serial.print(" counts - ");
  
  if (final_std < STABILITY_THRESHOLD) {
    Serial.println("EXCELLENT");
  } else if (final_std < STABILITY_THRESHOLD * 2) {
    Serial.println("GOOD");
  } else {
    Serial.println("POOR");
  }
  
  collecting = false;
}

// ============================================================================
// SETUP
// ============================================================================

void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 3000) { delay(10); }
  
  Serial.println("\n===================================");
  Serial.println("  STM32WL55 + HX711 READY");
  Serial.println("  Filtered Calibration Firmware");
  Serial.println("===================================");
  
  // Initialize HX711
  scale.begin(HX711_DOUT, HX711_SCK);
  
  if (!scale.is_ready()) {
    Serial.println("ERROR: HX711 not found!");
    while(1) { delay(1000); }
  }
  
  Serial.println("✓ HX711 initialized");
  
  // Stabilization
  Serial.println(">>> Stabilizing (3 seconds)...");
  delay(3000);
  Serial.println("✓ Ready for commands");
  
  Serial.println("\nCommands:");
  Serial.println("  <weight>  - Collect 100 samples at weight (e.g., 2800)");
  Serial.println("  test      - Quick stability check");
  Serial.println("  tare      - Reset zero point");
  Serial.println("  ready     - Check if stable");
  Serial.println();
}

// ============================================================================
// MAIN LOOP
// ============================================================================

void loop() {
  if (Serial.available() > 0) {
    String input = Serial.readStringUntil('\n');
    input.trim();
    input.toLowerCase();
    
    if (input == "test") {
      cmd_test();
    }
    else if (input == "tare") {
      cmd_tare();
    }
    else if (input == "ready") {
      cmd_ready();
    }
    else if (input.length() > 0) {
      // Try to parse as weight value
      int weight = input.toInt();
      if (weight >= 0) {
        cmd_collect_weight(weight);
      } else {
        Serial.println("ERROR: Unknown command");
      }
    }
  }
}