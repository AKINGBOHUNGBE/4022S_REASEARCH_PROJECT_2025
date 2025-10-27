/*
 * ============================================================================
 *  LOAD CELL 3-POINT CALIBRATION - STM32WL55 + HX711
 * ============================================================================
 */

#include "HX711.h"

// ============================================================================
// PIN CONFIGURATION
// ============================================================================
#define HX711_DOUT  PA11
#define HX711_SCK   PA12

// ============================================================================
// CALIBRATION CONSTANTS (3-Point Linear)
// ============================================================================
const double CAL_SLOPE  = 0.038989555632;
const double CAL_OFFSET = -4884.721885;

// ============================================================================
// MEASUREMENT CONFIGURATION
// ============================================================================
const int SAMPLES_PER_READING = 30;
const unsigned long DISPLAY_INTERVAL = 250;

// ============================================================================
// GLOBAL VARIABLES
// ============================================================================
HX711 scale;
float tare_offset = 0.0;
unsigned long last_display_time = 0;
bool continuous_mode = false;
bool csv_output_mode = false;

// ============================================================================
// CALIBRATION FUNCTION
// ============================================================================

float calc_weight(long raw_adc) {
  return (float)(CAL_SLOPE * raw_adc + CAL_OFFSET);
}

// ============================================================================
// MEASUREMENT FUNCTIONS
// ============================================================================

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

long get_averaged_adc() {
  long raw_readings[SAMPLES_PER_READING];
  int valid_samples = 0;
  
  for (int i = 0; i < SAMPLES_PER_READING; i++) {
    if (scale.wait_ready_timeout(100)) {
      raw_readings[valid_samples] = scale.read();
      valid_samples++;
    }
  }
  
  if (valid_samples < SAMPLES_PER_READING / 2) {
    return 0;
  }
  
  return median_filter(raw_readings, valid_samples);
}

void measure_and_display(float known_weight = -1) {
  Serial.println("\n>>> Taking measurement...");
  delay(500);
  
  long raw_adc = get_averaged_adc();
  
  if (raw_adc == 0) {
    Serial.println("[ERROR] Could not get stable reading!");
    return;
  }
  
  // Calculate weight
  float weight = calc_weight(raw_adc) - tare_offset;
  
  if (csv_output_mode) {
    // CSV format: timestamp,raw_adc,known_weight,measured_weight
    Serial.print(millis());
    Serial.print(",");
    Serial.print(raw_adc);
    Serial.print(",");
    if (known_weight >= 0) {
      Serial.print(known_weight, 2);
    } else {
      Serial.print("");
    }
    Serial.print(",");
    Serial.println(weight, 4);
  } else {
    // Human-readable format
    Serial.println("\n═══════════════════════════════════════════════════");
    Serial.println("  MEASUREMENT RESULT");
    Serial.println("═══════════════════════════════════════════════════");
    Serial.print("  Raw ADC:      ");
    Serial.println(raw_adc);
    
    Serial.print("  Weight:       ");
    Serial.print(weight, 2);
    Serial.println(" g");
    
    if (known_weight >= 0) {
      Serial.print("  Known Weight: ");
      Serial.print(known_weight, 2);
      Serial.println(" g");
      
      float error = weight - known_weight;
      float error_pct = (error / known_weight) * 100.0;
      
      Serial.print("  Error:        ");
      Serial.print(error, 2);
      Serial.print(" g  (");
      Serial.print(error_pct, 2);
      Serial.println("%)");
    }
    
    Serial.println("═══════════════════════════════════════════════════\n");
  }
}

// ============================================================================
// TARE FUNCTION
// ============================================================================

void tare_scale() {
  Serial.println("\n>>> TARING SCALE <<<");
  Serial.println(">>> Measuring zero point...");
  
  delay(1000);
  
  long raw_adc = get_averaged_adc();
  
  if (raw_adc == 0) {
    Serial.println("[ERROR] Could not get stable reading for tare!");
    return;
  }
  
  tare_offset = calc_weight(raw_adc);
  
  Serial.print("[OK] Tare complete! Zero offset: ");
  Serial.print(tare_offset, 2);
  Serial.println(" g\n");
}

// ============================================================================
// CONTINUOUS MONITORING
// ============================================================================

void continuous_display() {
  unsigned long current_time = millis();
  
  if (current_time - last_display_time < DISPLAY_INTERVAL) {
    return;
  }
  last_display_time = current_time;
  
  if (!scale.is_ready()) {
    return;
  }
  
  long raw_adc = scale.read();
  float weight = calc_weight(raw_adc) - tare_offset;
  
  if (csv_output_mode) {
    Serial.print(millis());
    Serial.print(",");
    Serial.print(raw_adc);
    Serial.print(",,");
    Serial.println(weight, 4);
  } else {
    Serial.print("Weight: ");
    Serial.print(weight, 1);
    Serial.print(" g  |  ADC: ");
    Serial.println(raw_adc);
  }
}

// ============================================================================
// HELP MENU
// ============================================================================

void print_help() {
  Serial.println("\n═══════════════════════════════════════════════════");
  Serial.println("  LOAD CELL COMMANDS");
  Serial.println("═══════════════════════════════════════════════════");
  Serial.println("  m - Take single measurement");
  Serial.println("  w - Measure with known weight");
  Serial.println("      Format: w1000  (for 1000g weight)");
  Serial.println("  t - Tare (zero) the scale");
  Serial.println("  s - Start/stop continuous monitoring");
  Serial.println("  c - Toggle CSV output mode");
  Serial.println("  d - Display raw ADC only");
  Serial.println("  h - Show this help menu");
  Serial.println("═══════════════════════════════════════════════════");
  Serial.println("\nFor automated testing with Python:");
  Serial.println("  1. Enable CSV mode: c");
  Serial.println("  2. Measure: w<weight>  (e.g., w5000)");
  Serial.println("═══════════════════════════════════════════════════\n");
}

// ============================================================================
// SETUP
// ============================================================================

void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 3000) { delay(10); }
  
  Serial.println("\n\n");
  Serial.println("╔════════════════════════════════════════════════╗");
  Serial.println("║  LOAD CELL - 3-POINT CALIBRATION               ║");
  Serial.println("║  STM32WL55 + HX711                             ║");
  Serial.println("╚════════════════════════════════════════════════╝");
  Serial.println();
  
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
  
  Serial.println("[OK] HX711 initialized\n");
  
  Serial.println("Stabilizing sensor (3 seconds)...");
  for (int i = 3; i > 0; i--) {
    Serial.print(i);
    Serial.print("... ");
    delay(1000);
  }
  Serial.println("Ready!\n");
  
  print_help();
}

// ============================================================================
// MAIN LOOP
// ============================================================================

void loop() {
  if (Serial.available()) {
    String input = Serial.readStringUntil('\n');
    input.trim();
    
    if (input.length() == 0) {
      return;
    }
    
    char cmd = input.charAt(0);
    
    switch(cmd) {
      case 'm':
      case 'M':
        measure_and_display();
        break;
        
      case 'w':
      case 'W':
        {
          // Parse weight from command (e.g., "w1000" for 1000g)
          String weight_str = input.substring(1);
          weight_str.trim();
          float known_weight = weight_str.toFloat();
          
          if (known_weight > 0) {
            Serial.print(">>> Measuring with known weight: ");
            Serial.print(known_weight, 2);
            Serial.println("g");
            measure_and_display(known_weight);
          } else {
            Serial.println("[ERROR] Invalid weight. Use format: w1000");
          }
        }
        break;
        
      case 't':
      case 'T':
        tare_scale();
        break;
        
      case 's':
      case 'S':
        continuous_mode = !continuous_mode;
        Serial.print("Continuous monitoring: ");
        Serial.println(continuous_mode ? "ON" : "OFF");
        if (continuous_mode && csv_output_mode) {
          Serial.println("timestamp,raw_adc,known_weight,measured_weight");
        }
        break;
        
      case 'c':
      case 'C':
        csv_output_mode = !csv_output_mode;
        Serial.print("CSV output mode: ");
        Serial.println(csv_output_mode ? "ON" : "OFF");
        if (csv_output_mode) {
          Serial.println("CSV Header: timestamp,raw_adc,known_weight,measured_weight");
        }
        break;
        
      case 'd':
      case 'D':
        if (scale.is_ready()) {
          Serial.println(scale.read());
        } else {
          Serial.println("[ERROR] Scale not ready");
        }
        break;
        
      case 'h':
      case 'H':
        print_help();
        break;
        
      default:
        Serial.println("[ERROR] Unknown command. Type 'h' for help.");
        break;
    }
  }
  
  if (continuous_mode) {
    continuous_display();
  }
  
  delay(50);
}