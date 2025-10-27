/*
 * ============================================================================
 *  POWER SUBSYSTEM TEST - ACTIVE MODE
 *  Measures power consumption during active operation
 *  Continuous sensor reading + SD logging + LoRa transmission
 *  2-minute duty cycle for faster testing
 * ============================================================================
 */

#include "HX711.h"
#include <DHT.h>
#include <STM32LowPower.h>
#include <STM32RTC.h>
#include <RadioLib.h>
#include <SPI.h>
#include <SD.h>

// ============================================================================
// PIN CONFIGURATION
// ============================================================================
#define HX711_DOUT       PA11
#define HX711_SCK        PA12
#define DHT_INSIDE_PIN   PA8
#define DHT_OUTSIDE_PIN  PB6
#define DHTTYPE          DHT22

// SD Card SPI Pins
#define CS_PIN           PA4
#define MOSI_PIN         PB5
#define MISO_PIN         PB4
#define SCK_PIN          PB3

// ============================================================================
// LORA CONFIGURATION
// ============================================================================
#define LORA_FREQUENCY      433.0
#define LORA_BANDWIDTH      125.0
#define LORA_SPREADING      11
#define LORA_CODING_RATE    7
#define LORA_TX_POWER       17
#define LORA_PREAMBLE       8
#define LORA_SYNC_WORD      0x12
#define MY_NODE_ID          1

// ============================================================================
// ACK/NACK CONFIGURATION
// ============================================================================
#define ACK_TIMEOUT_MS      3500
#define MAX_RETRIES         2

// ============================================================================
// POWER TEST CONFIGURATION
// ============================================================================
#define TEST_PHASE          "ACTIVE_POWER_TEST"
#define SLEEP_DURATION      120     // 2 minutes for faster testing
#define MAX_CYCLES          30      // 1 hour total test

// ============================================================================
// CALIBRATION CONSTANTS
// ============================================================================
const double CAL_SLOPE  = 0.038989555632;
const double CAL_OFFSET = -4884.721885;

// ============================================================================
// MEASUREMENT CONFIGURATION
// ============================================================================
const int SAMPLES_PER_READING = 20;
const int DHT_SAMPLES = 5;
const float HYSTERESIS_COMPENSATION = 1.003;

// STABILIZATION THRESHOLDS
const float WEIGHT_STABILITY_THRESHOLD = 3.0;      // Weight must not change by more than 3g
const unsigned long WEIGHT_STABILITY_TIME = 2000;  // For 2 seconds
const float TEMP_STABILITY_THRESHOLD = 0.3;        // Temperature must not change by more than 0.3°C
const float HUM_STABILITY_THRESHOLD = 1.0;         // Humidity must not change by more than 1%
const unsigned long DHT_STABILITY_TIME = 3000;     // For 3 seconds
const unsigned long MAX_STABILIZATION_TIME = 30000; // Max 30 seconds wait

// ============================================================================
// SD CARD FILES
// ============================================================================
#define SD_LOG_FILE "/POWERTEST_ACTIVE.CSV"
#define SYS_LOG_FILE "/SYSLOG_ACTIVE.TXT"
bool sd_available = false;
File f;

// ============================================================================
// PACKET STRUCTURES
// ============================================================================
typedef struct __attribute__((packed)) {
    uint8_t  header;
    uint16_t sequence;
    uint8_t  nodeId;
    uint32_t timestamp;
    
    float    weight;
    float    temp_inside;
    float    temp_outside;
    float    humidity_inside;
    float    humidity_outside;
    
    uint16_t crc;
} SensorPacket;

typedef struct __attribute__((packed)) {
    uint8_t  header;
    uint16_t sequence;
    uint8_t  nodeId;
    uint16_t crc;
} AckPacket;

#define PKT_SENSOR_DATA  0x01
#define PKT_ACK          0x02
#define PKT_NACK         0x03

// ============================================================================
// GLOBAL OBJECTS
// ============================================================================
HX711 scale;
DHT dhtInside(DHT_INSIDE_PIN, DHTTYPE);
DHT dhtOutside(DHT_OUTSIDE_PIN, DHTTYPE);
STM32RTC& rtc = STM32RTC::getInstance();
STM32WLx radio = new STM32WLx_Module();

static const uint32_t rfswitch_pins[5] = {PC_3, PC_4, PC_5, RADIOLIB_NC, RADIOLIB_NC};
static const Module::RfSwitchMode_t rfswitch_table[] = {
  {STM32WLx::MODE_IDLE,  {LOW,  LOW,  LOW}},
  {STM32WLx::MODE_RX,    {HIGH, HIGH, LOW}},
  {STM32WLx::MODE_TX_LP, {HIGH, HIGH, HIGH}},
  {STM32WLx::MODE_TX_HP, {HIGH, LOW,  HIGH}},
  END_OF_MODE_TABLE,
};

// ============================================================================
// GLOBAL STATE
// ============================================================================
uint32_t cycle_count = 0;
uint16_t packet_sequence = 0;
float tare_offset = 0.0;

float current_weight = 0.0;
float temp_inside = 0.0;
float temp_outside = 0.0;
float hum_inside = 0.0;
float hum_outside = 0.0;

volatile bool txDone = false;
volatile bool rxDone = false;

// ============================================================================
// STABILITY TRACKING
// ============================================================================
float last_stable_weight = 0.0;
unsigned long last_weight_change_time = 0;
bool weight_is_stable = false;

float last_stable_temp_in = 0.0;
float last_stable_temp_out = 0.0;
float last_stable_hum_in = 0.0;
float last_stable_hum_out = 0.0;
unsigned long last_dht_change_time = 0;
bool dht_is_stable = false;

unsigned long stabilization_start_time = 0;

// ============================================================================
// CRC FUNCTIONS
// ============================================================================
uint16_t calculateCRC16(uint8_t *data, uint16_t length) {
    uint16_t crc = 0xFFFF;
    for (uint16_t i = 0; i < length; i++) {
        crc ^= data[i];
        for (uint8_t j = 0; j < 8; j++) {
            if (crc & 0x0001) {
                crc = (crc >> 1) ^ 0xA001;
            } else {
                crc >>= 1;
            }
        }
    }
    return crc;
}

bool verifyCRC_Ack(AckPacket* pkt) {
  uint16_t receivedCRC = pkt->crc;
  uint16_t calculatedCRC = calculateCRC16((uint8_t*)pkt, sizeof(AckPacket) - 2);
  return (receivedCRC == calculatedCRC);
}

// ============================================================================
// SD CARD FUNCTIONS
// ============================================================================
bool setup_sd_card() {
  Serial.println("\n=== SD CARD INITIALIZATION ===");
  pinMode(CS_PIN, OUTPUT);
  digitalWrite(CS_PIN, HIGH);
  SPI.setSCLK(SCK_PIN);
  SPI.setMISO(MISO_PIN);
  SPI.setMOSI(MOSI_PIN);
  SPI.begin();
  delay(100);
  
  if (!SD.begin(CS_PIN)) {
    Serial.println("[SD] Init FAILED");
    sd_available = false;
    return false;
  }
  Serial.println("[SD] ✓ Init OK!");
  
  // Delete old files to start fresh
  if (SD.exists(SD_LOG_FILE)) {
    SD.remove(SD_LOG_FILE);
    Serial.println("[SD] Removed old power test file");
  }
  if (SD.exists(SYS_LOG_FILE)) {
    SD.remove(SYS_LOG_FILE);
    Serial.println("[SD] Removed old system log");
  }
  
  sd_available = true;
  
  // Create data file with header
  f = SD.open(SD_LOG_FILE, FILE_WRITE);
  if (!f) { 
    Serial.println("[SD] ✗ Cannot create data file");
    sd_available = false;
    return false;
  }
  
  f.println("timestamp,cycle_num,weight_g,temp_int_C,hum_int_RH,temp_ext_C,hum_ext_RH,lora_success,lora_retries,sd_write_ms,stab_time_s");
  f.flush();
  f.close();
  Serial.println("[SD] ✓ Created data file");
  
  // Create system log
  f = SD.open(SYS_LOG_FILE, FILE_WRITE);
  if (!f) { 
    Serial.println("[SD] ⚠ Cannot create system log (optional)");
  } else {
    f.println("=== ACTIVE POWER TEST SYSTEM LOG ===");
    f.flush();
    f.close();
    Serial.println("[SD] ✓ Created system log");
  }
  
  return true;
}

void log_system_event(const char* level, const char* message) {
  if (!sd_available) return;
  
  f = SD.open(SYS_LOG_FILE, FILE_WRITE);
  if (f) {
    f.print(rtc.getEpoch());
    f.print(" [");
    f.print(level);
    f.print("] ");
    f.println(message);
    f.flush();
    f.close();
  }
}

void log_sensor_data(uint8_t tx_success, uint8_t retries, uint16_t sd_write_ms, unsigned long stab_time) {
  if (!sd_available) return;
  
  f = SD.open(SD_LOG_FILE, FILE_WRITE);
  if (!f) {
    Serial.println("[SD] ✗ Write failed!");
    return;
  }
  
  // timestamp
  f.print(rtc.getEpoch());
  f.print(",");
  
  // cycle_num
  f.print(cycle_count);
  f.print(",");
  
  // weight_g
  f.print(current_weight, 2);
  f.print(",");
  
  // temp_int_C
  f.print(temp_inside, 1);
  f.print(",");
  
  // hum_int_RH
  f.print(hum_inside, 1);
  f.print(",");
  
  // temp_ext_C
  f.print(temp_outside, 1);
  f.print(",");
  
  // hum_ext_RH
  f.print(hum_outside, 1);
  f.print(",");
  
  // lora_success
  f.print(tx_success);
  f.print(",");
  
  // lora_retries
  f.print(retries);
  f.print(",");
  
  // sd_write_ms
  f.print(sd_write_ms);
  f.print(",");
  
  // stab_time_s
  f.println(stab_time);
  
  f.flush();
  f.close();
  
  Serial.println("[SD] ✓ Data logged");
}

// ============================================================================
// RTC FUNCTIONS
// ============================================================================
void rtc_alarm_callback(void* data) {
  (void)data;
}

void setup_rtc() {
  rtc.begin();
  rtc.setEpoch(0);
  Serial.println("[RTC] ✓ Initialized");
}

// ============================================================================
// LORA SETUP
// ============================================================================
void setFlag_txDone(void) { txDone = true; }
void setFlag_rxDone(void) { rxDone = true; }

bool setup_lora() {
  Serial.println("\n=== LORA INITIALIZATION ===");
  
  radio.setRfSwitchTable(rfswitch_pins, rfswitch_table);
  
  int state = radio.begin(LORA_FREQUENCY, LORA_BANDWIDTH, LORA_SPREADING, 
                          LORA_CODING_RATE, LORA_SYNC_WORD, LORA_TX_POWER, 
                          LORA_PREAMBLE, 0);
  
  if (state == RADIOLIB_ERR_NONE) {
    Serial.println("[LoRa] ✓ Init OK!");
  } else {
    Serial.print("[LoRa] ✗ Init FAILED, code: ");
    Serial.println(state);
    return false;
  }
  
  radio.setCRC(true);
  radio.setDio0Action(setFlag_txDone);
  radio.setDio1Action(setFlag_rxDone);
  
  Serial.print("[LoRa] Freq: ");
  Serial.print(LORA_FREQUENCY);
  Serial.print(" MHz | SF");
  Serial.print(LORA_SPREADING);
  Serial.print(" | BW ");
  Serial.print(LORA_BANDWIDTH);
  Serial.print(" kHz | Pwr ");
  Serial.print(LORA_TX_POWER);
  Serial.println(" dBm");
  
  return true;
}

// ============================================================================
// LORA TRANSMISSION WITH ACK
// ============================================================================
bool transmit_sensor_data(uint8_t* retry_count) {
  SensorPacket pkt;
  pkt.header = PKT_SENSOR_DATA;
  pkt.sequence = packet_sequence++;
  pkt.nodeId = MY_NODE_ID;
  pkt.timestamp = rtc.getEpoch();
  
  pkt.weight = current_weight;
  pkt.temp_inside = temp_inside;
  pkt.temp_outside = temp_outside;
  pkt.humidity_inside = hum_inside;
  pkt.humidity_outside = hum_outside;
  
  pkt.crc = calculateCRC16((uint8_t*)&pkt, sizeof(SensorPacket) - 2);
  
  *retry_count = 0;
  
  for (uint8_t attempt = 0; attempt <= MAX_RETRIES; attempt++) {
    Serial.print("\n[LoRa] TX Attempt ");
    Serial.print(attempt + 1);
    Serial.print("/");
    Serial.println(MAX_RETRIES + 1);
    
    txDone = false;
    int state = radio.startTransmit((uint8_t*)&pkt, sizeof(pkt));
    
    if (state != RADIOLIB_ERR_NONE) {
      Serial.print("[LoRa] ✗ TX failed, code ");
      Serial.println(state);
      (*retry_count)++;
      delay(500);
      continue;
    }
    
    unsigned long tx_start = millis();
    while (!txDone && (millis() - tx_start < 5000)) {
      delay(10);
    }
    
    if (!txDone) {
      Serial.println("[LoRa] ✗ TX timeout");
      (*retry_count)++;
      delay(500);
      continue;
    }
    
    Serial.println("[LoRa] ✓ TX done, waiting for ACK...");
    
    // Wait for ACK
    rxDone = false;
    state = radio.startReceive();
    if (state != RADIOLIB_ERR_NONE) {
      Serial.print("[LoRa] ✗ RX start failed, code ");
      Serial.println(state);
      (*retry_count)++;
      delay(500);
      continue;
    }
    
    unsigned long ack_start = millis();
    while (!rxDone && (millis() - ack_start < ACK_TIMEOUT_MS)) {
      delay(10);
    }
    
    if (!rxDone) {
      Serial.println("[LoRa] ✗ ACK timeout");
      radio.standby();
      (*retry_count)++;
      delay(500);
      continue;
    }
    
    // Read ACK packet
    uint8_t ackBuf[sizeof(AckPacket)];
    int bytes_read = radio.readData(ackBuf, sizeof(AckPacket));
    
    if (bytes_read != sizeof(AckPacket)) {
      Serial.println("[LoRa] ✗ Invalid ACK size");
      (*retry_count)++;
      delay(500);
      continue;
    }
    
    AckPacket* ackPkt = (AckPacket*)ackBuf;
    
    if (!verifyCRC_Ack(ackPkt)) {
      Serial.println("[LoRa] ✗ ACK CRC failed");
      (*retry_count)++;
      delay(500);
      continue;
    }
    
    if (ackPkt->header == PKT_ACK && ackPkt->sequence == pkt.sequence) {
      Serial.println("[LoRa] ✓ ACK received!");
      return true;
    } else if (ackPkt->header == PKT_NACK) {
      Serial.println("[LoRa] ✗ NACK received");
      (*retry_count)++;
      delay(500);
      continue;
    } else {
      Serial.println("[LoRa] ✗ Wrong ACK sequence");
      (*retry_count)++;
      delay(500);
      continue;
    }
  }
  
  Serial.println("[LoRa] ✗ Max retries exceeded");
  return false;
}

// ============================================================================
// WEIGHT MEASUREMENT
// ============================================================================
float calc_weight(long adc_value) {
  double weight_raw = CAL_SLOPE * adc_value + CAL_OFFSET;
  return (float)(weight_raw * HYSTERESIS_COMPENSATION);
}

float measure_weight() {
  const int MAX_ATTEMPTS = 5;
  float readings[SAMPLES_PER_READING];
  int valid_count = 0;
  int attempts = 0;
  
  while (valid_count < SAMPLES_PER_READING && attempts < MAX_ATTEMPTS * SAMPLES_PER_READING) {
    if (scale.wait_ready_timeout(200)) {
      long raw = scale.read();
      float weight = calc_weight(raw);
      readings[valid_count] = weight;
      valid_count++;
    }
    attempts++;
    delay(10);
  }
  
  if (valid_count == 0) {
    Serial.println("[HX711] ✗ No valid readings!");
    return current_weight;
  }
  
  // Sort for median
  for (int i = 0; i < valid_count - 1; i++) {
    for (int j = i + 1; j < valid_count; j++) {
      if (readings[i] > readings[j]) {
        float temp = readings[i];
        readings[i] = readings[j];
        readings[j] = temp;
      }
    }
  }
  
  float median = readings[valid_count / 2];
  float tared_weight = median - tare_offset;
  
  return tared_weight;
}

// ============================================================================
// DHT MEASUREMENT
// ============================================================================
void read_dht_sensors() {
  float temp_in_sum = 0, temp_out_sum = 0;
  float hum_in_sum = 0, hum_out_sum = 0;
  int valid_in = 0, valid_out = 0;
  
  for (int i = 0; i < DHT_SAMPLES; i++) {
    float ti = dhtInside.readTemperature();
    float hi = dhtInside.readHumidity();
    
    if (!isnan(ti) && !isnan(hi)) {
      temp_in_sum += ti;
      hum_in_sum += hi;
      valid_in++;
    }
    
    delay(100);
    
    float to = dhtOutside.readTemperature();
    float ho = dhtOutside.readHumidity();
    
    if (!isnan(to) && !isnan(ho)) {
      temp_out_sum += to;
      hum_out_sum += ho;
      valid_out++;
    }
    
    delay(100);
  }
  
  if (valid_in > 0) {
    temp_inside = temp_in_sum / valid_in;
    hum_inside = hum_in_sum / valid_in;
  } else {
    Serial.println("[DHT] ✗ Inside sensor failed");
  }
  
  if (valid_out > 0) {
    temp_outside = temp_out_sum / valid_out;
    hum_outside = hum_out_sum / valid_out;
  } else {
    Serial.println("[DHT] ✗ Outside sensor failed");
  }
}

// ============================================================================
// STABILITY CHECKING
// ============================================================================
void check_weight_stability(float new_weight) {
  if (abs(new_weight - last_stable_weight) > WEIGHT_STABILITY_THRESHOLD) {
    last_stable_weight = new_weight;
    last_weight_change_time = millis();
    weight_is_stable = false;
  } else {
    if (millis() - last_weight_change_time >= WEIGHT_STABILITY_TIME) {
      weight_is_stable = true;
    }
  }
}

void check_dht_stability() {
  bool temp_in_changed = abs(temp_inside - last_stable_temp_in) > TEMP_STABILITY_THRESHOLD;
  bool temp_out_changed = abs(temp_outside - last_stable_temp_out) > TEMP_STABILITY_THRESHOLD;
  bool hum_in_changed = abs(hum_inside - last_stable_hum_in) > HUM_STABILITY_THRESHOLD;
  bool hum_out_changed = abs(hum_outside - last_stable_hum_out) > HUM_STABILITY_THRESHOLD;
  
  if (temp_in_changed || temp_out_changed || hum_in_changed || hum_out_changed) {
    last_stable_temp_in = temp_inside;
    last_stable_temp_out = temp_outside;
    last_stable_hum_in = hum_inside;
    last_stable_hum_out = hum_outside;
    last_dht_change_time = millis();
    dht_is_stable = false;
  } else {
    if (millis() - last_dht_change_time >= DHT_STABILITY_TIME) {
      dht_is_stable = true;
    }
  }
}

bool all_sensors_stable() {
  return weight_is_stable && dht_is_stable;
}

// ============================================================================
// POWER MANAGEMENT
// ============================================================================
void power_up_sensors() {
  scale.begin(HX711_DOUT, HX711_SCK);
  delay(100);
  scale.power_up();
  delay(100);
  
  dhtInside.begin();
  dhtOutside.begin();
  delay(2000);
}

void power_down_sensors() {
  scale.power_down();
}

void enter_deep_sleep() {
  Serial.println("\n[SLEEP] Entering deep sleep (2 min)...");
  Serial.flush();
  delay(100);
  
  LowPower.enableWakeupFrom(&rtc, rtc_alarm_callback);
  rtc.setAlarmEpoch(rtc.getEpoch() + SLEEP_DURATION);
  LowPower.deepSleep();
  
  delay(10);
}

// ============================================================================
// MAIN CYCLE WITH STABILIZATION
// ============================================================================
void run_measurement_cycle() {
  cycle_count++;
  
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.print("║   ⚡ ACTIVE POWER TEST - Cycle ");
  Serial.print(cycle_count);
  Serial.print(" / ");
  Serial.print(MAX_CYCLES);
  Serial.println("               ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  
  power_up_sensors();
  
  // Reset stability flags
  weight_is_stable = false;
  dht_is_stable = false;
  stabilization_start_time = millis();
  last_weight_change_time = millis();
  last_dht_change_time = millis();
  
  Serial.println("\n[STABILIZING] Waiting for stable readings...");
  
  // Wait for stabilization
  while (!all_sensors_stable()) {
    // Check timeout
    if (millis() - stabilization_start_time >= MAX_STABILIZATION_TIME) {
      Serial.println("\n[STABILIZING] ⚠ Timeout reached - using current values");
      break;
    }
    
    // Measure weight
    current_weight = measure_weight();
    check_weight_stability(current_weight);
    
    // Read DHT sensors
    read_dht_sensors();
    check_dht_stability();
    
    // Print status every 2 seconds
    unsigned long elapsed = millis() - stabilization_start_time;
    if (elapsed % 2000 < 100) {
      Serial.print("[STABILIZING] Weight:");
      Serial.print(weight_is_stable ? "✓" : "•");
      Serial.print(" DHT:");
      Serial.print(dht_is_stable ? "✓" : "•");
      Serial.print(" (");
      Serial.print(elapsed / 1000);
      Serial.println("s)");
    }
    
    delay(100);
  }
  
  unsigned long stabilization_time = (millis() - stabilization_start_time) / 1000;
  
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║            📊 STABLE READINGS ACHIEVED                     ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  Serial.print("  Stabilization time: ");
  Serial.print(stabilization_time);
  Serial.println(" seconds");
  Serial.print("  Weight: ");
  Serial.print(current_weight, 1);
  Serial.println(" g");
  Serial.print("  Temp IN: ");
  Serial.print(temp_inside, 1);
  Serial.print("°C | OUT: ");
  Serial.print(temp_outside, 1);
  Serial.println("°C");
  Serial.print("  Hum IN: ");
  Serial.print(hum_inside, 1);
  Serial.print("% | OUT: ");
  Serial.print(hum_outside, 1);
  Serial.println("%");
  
  // Transmit data
  uint8_t retries = 0;
  bool tx_success = transmit_sensor_data(&retries);
  
  // Log to SD card
  unsigned long log_start = millis();
  log_sensor_data(tx_success ? 1 : 0, retries, (uint16_t)(millis() - log_start), stabilization_time);
  
  power_down_sensors();
  
  if (cycle_count >= MAX_CYCLES) {
    Serial.println("\n╔════════════════════════════════════════════════════════════╗");
    Serial.println("║          ✓ ACTIVE POWER TEST COMPLETE (1 hour)            ║");
    Serial.println("╠════════════════════════════════════════════════════════════╣");
    Serial.println("║                                                            ║");
    Serial.println("║  NEXT STEPS:                                               ║");
    Serial.println("║  1. Record final battery voltage                          ║");
    Serial.println("║  2. Calculate power consumption from voltage drop         ║");
    Serial.println("║  3. Remove SD card and analyze data                       ║");
    Serial.println("║  4. Flash SLEEP test firmware                             ║");
    Serial.println("║                                                            ║");
    Serial.println("╚════════════════════════════════════════════════════════════╝");
    
    log_system_event("INFO", "Active power test complete - 30 cycles");
    
    while(1) delay(1000);
  }
  
  enter_deep_sleep();
}

// ============================================================================
// SETUP
// ============================================================================
void setup() {
  Serial.begin(115200);
  delay(1000);
  
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║   ⚡ POWER SUBSYSTEM TEST - ACTIVE MODE                   ║");
  Serial.println("║      Measuring active power consumption                    ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  
  Serial.println("\n[CONFIG] 30 cycles × 2 min = 1 hour");
  Serial.println("[CONFIG] All subsystems active:");
  Serial.println("[CONFIG]   - Sensors (HX711 + 2× DHT22)");
  Serial.println("[CONFIG]   - SD card logging");
  Serial.println("[CONFIG]   - LoRa transmission with ACK");
  Serial.println("[CONFIG]   - Short sleep between cycles");
  
  setup_rtc();
  LowPower.begin();
  
  if (!setup_sd_card()) {
    Serial.println("[FATAL] SD card required!");
    while(1) delay(1000);
  }
  
  log_system_event("INFO", "Active power test started");
  
  setup_lora();
  
  power_up_sensors();
  
  Serial.println("\n[MODE] Absolute weight measurement (no taring)");
  tare_offset = 0.0;
  
  Serial.println("\n[INIT] Taking initial reading...");
  delay(2000);
  current_weight = measure_weight();
  
  Serial.print("[INIT] Current weight: ");
  Serial.print(current_weight, 1);
  Serial.println(" g");
  
  Serial.println("\n[POWER] Record starting battery voltage now!");
  Serial.println("[READY] Starting in 10 seconds...");
  delay(10000);
  
  cycle_count = 0;
  
  Serial.println("\n[START] Active power test begins now!");
}

// ============================================================================
// LOOP
// ============================================================================
void loop() {
  run_measurement_cycle();
  delay(100);
}
