/*
 * ============================================================================
 *  BEEHIVE MONITORING TX - INDOOR TEST (12 hours) - WITH STABILIZATION
 *  Design 1 MVP - Indoor Phase
 *  144 cycles × 5 minutes = 12 hours
 *  Waits for stable readings before transmission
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
// INDOOR TEST CONFIGURATION
// ============================================================================
#define TEST_PHASE          "INDOOR"
#define SLEEP_DURATION      300     // 5 minutes
#define MAX_CYCLES          144     // 12 hours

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
#define SD_LOG_FILE "/HIVEDATA.CSV"
#define SYS_LOG_FILE "/SYSLOG.TXT"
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
    Serial.println("[SD] Removed old HIVEDATA.CSV");
  }
  if (SD.exists(SYS_LOG_FILE)) {
    SD.remove(SYS_LOG_FILE);
    Serial.println("[SD] Removed old SYSLOG.TXT");
  }
  
  sd_available = true;
  
  // Create HIVEDATA.CSV with header
  f = SD.open(SD_LOG_FILE, FILE_WRITE);
  if (!f) { 
    Serial.println("[SD] ✗ Cannot create HIVEDATA.CSV");
    sd_available = false;
    return false;
  }
  
  f.println("timestamp,cycle_num,weight_g,temp_int_C,hum_int_RH,temp_ext_C,hum_ext_RH,lora_success,lora_retries,sd_write_ms,stab_time_s");
  f.flush();
  f.close();
  Serial.println("[SD] ✓ Created HIVEDATA.CSV");
  
  // Create SYSLOG.TXT
  f = SD.open(SYS_LOG_FILE, FILE_WRITE);
  if (!f) { 
    Serial.println("[SD] ⚠ Cannot create SYSLOG.TXT (optional)");
  } else {
    f.println("=== INDOOR TEST SYSTEM LOG ===");
    f.flush();
    f.close();
    Serial.println("[SD] ✓ Created SYSLOG.TXT");
  }
  
  Serial.println("[SD] ✓ SD card ready for logging");
  return true;
}

void log_system_event(const char* level, const char* message) {
  if (!sd_available) return;
  
  pinMode(CS_PIN, OUTPUT);
  digitalWrite(CS_PIN, HIGH);
  SPI.setSCLK(SCK_PIN);
  SPI.setMISO(MISO_PIN);
  SPI.setMOSI(MOSI_PIN);
  
  if (!SD.begin(CS_PIN)) return;
  
  f = SD.open(SYS_LOG_FILE, FILE_WRITE);
  if (!f) return;
  
  char timestamp[32];
  uint32_t epoch = rtc.getEpoch();
  sprintf(timestamp, "%lu", epoch);
  
  f.print("[");
  f.print(timestamp);
  f.print("] ");
  f.print(level);
  f.print(" - ");
  f.println(message);
  
  f.flush();
  f.close();
  
  Serial.print("[SYS_LOG] ");
  Serial.print(level);
  Serial.print(": ");
  Serial.println(message);
}

bool log_sensor_data(uint8_t lora_success, uint8_t lora_retries, uint16_t write_ms, uint16_t stab_time) {
  if (!sd_available) return false;
  
  pinMode(CS_PIN, OUTPUT);
  digitalWrite(CS_PIN, HIGH);
  SPI.setSCLK(SCK_PIN);
  SPI.setMISO(MISO_PIN);
  SPI.setMOSI(MOSI_PIN);
  
  if (!SD.begin(CS_PIN)) return false;
  
  f = SD.open(SD_LOG_FILE, FILE_WRITE);
  if (!f) return false;
  
  f.print(rtc.getEpoch()); f.print(',');
  f.print(cycle_count); f.print(',');
  f.print(current_weight, 1); f.print(',');
  f.print(temp_inside, 1); f.print(',');
  f.print(hum_inside, 1); f.print(',');
  f.print(temp_outside, 1); f.print(',');
  f.print(hum_outside, 1); f.print(',');
  f.print(lora_success); f.print(',');
  f.print(lora_retries); f.print(',');
  f.print(write_ms); f.print(',');
  f.println(stab_time);
  
  f.flush();
  f.close();
  
  Serial.println("[SD] ✓ Data logged");
  return true;
}

// ============================================================================
// RTC SETUP
// ============================================================================
void setup_rtc() {
  rtc.begin();
  rtc.setClockSource(STM32RTC::LSI_CLOCK);
  
  if (rtc.getEpoch() < 1000000) {
    rtc.setEpoch(1729180800);
  }
  
  Serial.print("[RTC] Epoch: ");
  Serial.println(rtc.getEpoch());
}

void rtc_alarm_callback(void *data) {
  (void)data;
}

// ============================================================================
// LORA CALLBACKS
// ============================================================================
void setTxFlag(void) { txDone = true; }
void setRxFlag(void) { rxDone = true; }

// ============================================================================
// LORA SETUP
// ============================================================================
void setup_lora() {
  Serial.println("\n[LoRa] Initializing...");
  
  radio.setRfSwitchTable(rfswitch_pins, rfswitch_table);
  
  int state = radio.begin(LORA_FREQUENCY);
  if (state != RADIOLIB_ERR_NONE) {
    Serial.print("[LoRa] Init failed: ");
    Serial.println(state);
    log_system_event("ERROR", "LoRa init failed");
    return;
  }
  
  radio.setTCXO(1.7);
  radio.setSpreadingFactor(LORA_SPREADING);
  radio.setBandwidth(LORA_BANDWIDTH);
  radio.setCodingRate(LORA_CODING_RATE);
  radio.setOutputPower(LORA_TX_POWER);
  radio.setPreambleLength(LORA_PREAMBLE);
  radio.setSyncWord(LORA_SYNC_WORD);
  radio.setCRC(true);
  
  Serial.println("[LoRa] ✓ Configured");
}

// ============================================================================
// ACK RECEPTION
// ============================================================================
bool wait_for_ack(uint16_t expected_sequence) {
  radio.setDio1Action(setRxFlag);
  
  int state = radio.startReceive();
  if (state != RADIOLIB_ERR_NONE) return false;
  
  rxDone = false;
  unsigned long startTime = millis();
  
  while (!rxDone && (millis() - startTime < ACK_TIMEOUT_MS)) {
    delay(1);
  }
  
  if (!rxDone) {
    radio.standby();
    return false;
  }
  
  AckPacket ack;
  state = radio.readData((uint8_t*)&ack, sizeof(AckPacket));
  
  if (state != RADIOLIB_ERR_NONE) return false;
  if (!verifyCRC_Ack(&ack)) return false;
  if (ack.sequence != expected_sequence) return false;
  
  return (ack.header == PKT_ACK);
}

// ============================================================================
// TRANSMIT WITH RETRIES
// ============================================================================
bool transmit_sensor_data(uint8_t* retries_used) {
  SensorPacket pkt;
  memset(&pkt, 0, sizeof(SensorPacket));
  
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
  
  *retries_used = 0;
  bool success = false;
  
  for (int attempt = 0; attempt <= MAX_RETRIES; attempt++) {
    if (attempt > 0) (*retries_used)++;
    
    radio.setDio1Action(setTxFlag);
    txDone = false;
    
    int state = radio.startTransmit((uint8_t*)&pkt, sizeof(SensorPacket));
    if (state != RADIOLIB_ERR_NONE) continue;
    
    unsigned long txStart = millis();
    while (!txDone && (millis() - txStart < 5000)) delay(1);
    
    if (!txDone) continue;
    
    radio.finishTransmit();
    
    if (wait_for_ack(pkt.sequence)) {
      success = true;
      break;
    }
  }
  
  return success;
}

// ============================================================================
// WEIGHT MEASUREMENT
// ============================================================================
float calc_weight(long raw_adc) {
  return (float)(CAL_SLOPE * raw_adc + CAL_OFFSET);
}

long median_filter(long readings[], int count) {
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

float measure_weight() {
  if (!scale.is_ready()) return current_weight;
  
  long raw_readings[SAMPLES_PER_READING];
  int valid_samples = 0;
  
  for (int i = 0; i < SAMPLES_PER_READING; i++) {
    if (scale.wait_ready_timeout(100)) {
      raw_readings[valid_samples] = scale.read();
      valid_samples++;
    }
  }
  
  if (valid_samples < SAMPLES_PER_READING / 2) return current_weight;
  
  long median_adc = median_filter(raw_readings, valid_samples);
  float raw_weight = calc_weight(median_adc);
  float tared_weight = raw_weight - tare_offset;
  tared_weight *= HYSTERESIS_COMPENSATION;
  
  return tared_weight;
}

// ============================================================================
// DHT MEASUREMENT
// ============================================================================
bool read_dht_sensors() {
  float temp_in_sum = 0.0, hum_in_sum = 0.0;
  float temp_out_sum = 0.0, hum_out_sum = 0.0;
  int valid_in = 0, valid_out = 0;
  
  for (int i = 0; i < DHT_SAMPLES; i++) {
    float t_in = dhtInside.readTemperature();
    float h_in = dhtInside.readHumidity();
    if (!isnan(t_in) && !isnan(h_in)) {
      temp_in_sum += t_in;
      hum_in_sum += h_in;
      valid_in++;
    }
    
    float t_out = dhtOutside.readTemperature();
    float h_out = dhtOutside.readHumidity();
    if (!isnan(t_out) && !isnan(h_out)) {
      temp_out_sum += t_out;
      hum_out_sum += h_out;
      valid_out++;
    }
    
    if (i < DHT_SAMPLES - 1) delay(100);
  }
  
  if (valid_in < DHT_SAMPLES / 2 || valid_out < DHT_SAMPLES / 2) {
    return false;
  }
  
  temp_inside = temp_in_sum / valid_in;
  hum_inside = hum_in_sum / valid_in;
  temp_outside = temp_out_sum / valid_out;
  hum_outside = hum_out_sum / valid_out;
  
  return true;
}

// ============================================================================
// STABILITY CHECKING
// ============================================================================
bool check_weight_stability(float weight) {
  unsigned long current_time = millis();
  
  // Check if weight has changed significantly
  if (abs(weight - last_stable_weight) > WEIGHT_STABILITY_THRESHOLD) {
    last_stable_weight = weight;
    last_weight_change_time = current_time;
    weight_is_stable = false;
    return false;
  }
  
  // Check if it's been stable long enough
  if (current_time - last_weight_change_time >= WEIGHT_STABILITY_TIME) {
    weight_is_stable = true;
    return true;
  }
  
  return false;
}

bool check_dht_stability() {
  unsigned long current_time = millis();
  
  // Check if temp/humidity changed significantly
  bool temp_changed = abs(temp_inside - last_stable_temp_in) > TEMP_STABILITY_THRESHOLD ||
                      abs(temp_outside - last_stable_temp_out) > TEMP_STABILITY_THRESHOLD;
  bool hum_changed = abs(hum_inside - last_stable_hum_in) > HUM_STABILITY_THRESHOLD ||
                     abs(hum_outside - last_stable_hum_out) > HUM_STABILITY_THRESHOLD;
  
  if (temp_changed || hum_changed) {
    last_stable_temp_in = temp_inside;
    last_stable_temp_out = temp_outside;
    last_stable_hum_in = hum_inside;
    last_stable_hum_out = hum_outside;
    last_dht_change_time = current_time;
    dht_is_stable = false;
    return false;
  }
  
  // Check if it's been stable long enough
  if (current_time - last_dht_change_time >= DHT_STABILITY_TIME) {
    dht_is_stable = true;
    return true;
  }
  
  return false;
}

bool all_sensors_stable() {
  return weight_is_stable && dht_is_stable;
}

// ============================================================================
// TARE
// ============================================================================
void quick_tare() {
  Serial.println("\n[TARE] Calibrating zero...");
  
  float zero_readings[10];
  int valid_readings = 0;
  
  for (int i = 0; i < 10; i++) {
    if (scale.wait_ready_timeout(200)) {
      long raw_adc = scale.read();
      zero_readings[valid_readings] = calc_weight(raw_adc);
      valid_readings++;
    }
    delay(50);
  }
  
  if (valid_readings < 5) {
    Serial.println("[TARE] ✗ Failed");
    return;
  }
  
  float sum = 0;
  for (int i = 0; i < valid_readings; i++) sum += zero_readings[i];
  tare_offset = sum / valid_readings;
  
  current_weight = 0.0;
  
  Serial.print("[TARE] ✓ Offset: ");
  Serial.print(tare_offset, 2);
  Serial.println(" g");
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
  Serial.println("\n[SLEEP] Entering deep sleep (5 min)...");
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
  Serial.print("║   🏠 INDOOR TEST - Cycle ");
  Serial.print(cycle_count);
  Serial.print(" / ");
  Serial.print(MAX_CYCLES);
  Serial.println("                     ║");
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
    Serial.println("║          ✓ INDOOR TEST COMPLETE (12 hours)                ║");
    Serial.println("╠════════════════════════════════════════════════════════════╣");
    Serial.println("║                                                            ║");
    Serial.println("║  1. Remove SD card - data saved!                          ║");
    Serial.println("║  2. Record battery voltage                                ║");
    Serial.println("║  3. Move system to OUTDOOR location                       ║");
    Serial.println("║  4. Flash OUTDOOR firmware                                ║");
    Serial.println("║  5. Re-insert SD card (data will be appended)             ║");
    Serial.println("║                                                            ║");
    Serial.println("╚════════════════════════════════════════════════════════════╝");
    
    log_system_event("INFO", "Indoor test complete - 144 cycles");
    
    while(1) delay(1000);
  }
  
  enter_deep_sleep();
}

// ============================================================================
// SETUP
// ============================================================================
void setup() {
    // === CRITICAL: MUST BE FIRST LINE ===
  //delay(10000); // 10 sec safety window for programming
  
  Serial.begin(115200);

  delay(1000);
  
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║   🏠 BEEHIVE MONITORING - INDOOR TEST (12 hours)         ║");
  Serial.println("║              WITH STABILIZATION                            ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  
  Serial.println("\n[CONFIG] 144 cycles × 5 min = 12 hours");
  Serial.println("[CONFIG] Indoor phase - controlled environment");
  Serial.println("[CONFIG] Waits for stable readings before transmission");
  
  setup_rtc();
  LowPower.begin();
  
  if (!setup_sd_card()) {
    Serial.println("[FATAL] SD card required!");
    while(1) delay(1000);
  }
  
  log_system_event("INFO", "Indoor test started");
  
  setup_lora();
  
  power_up_sensors();
  
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║              ABSOLUTE WEIGHT MEASUREMENT MODE              ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  Serial.println("[MODE] No taring - measuring absolute weight");
  Serial.println("[MODE] Current weight will be read as-is");
  
  // Set tare offset to zero - no offset applied
  tare_offset = 0.0;
  
  Serial.println("\n[INIT] Taking initial reading...");
  delay(2000);
  current_weight = measure_weight();
  
  Serial.print("[INIT] Current weight on scale: ");
  Serial.print(current_weight, 1);
  Serial.println(" g");
  
  Serial.println("\n[READY] System will monitor absolute weight throughout test");
  Serial.println("[READY] Starting in 10 seconds...");
  delay(10000);
  
  cycle_count = 0;
  
  Serial.println("\n[START] Indoor test begins now!");
}

// ============================================================================
// LOOP
// ============================================================================
void loop() {
  run_measurement_cycle();
  delay(100);
}