/*
 * ============================================================================
 *  LOAD CELL MONITORING - STM32WL55 TX with ACK/NACK
 *  15km Range Optimized with Retransmission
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
// TYPE DEFINITIONS
// ============================================================================
struct DHT_Reading {
  float temperature;
  float humidity;
  bool valid;
};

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
// LORA CONFIGURATION (OPTIMIZED FOR 15KM)
// ============================================================================
#define LORA_FREQUENCY      433.0
#define LORA_BANDWIDTH      125.0
#define LORA_SPREADING      11        // Increased from 10 for better range
#define LORA_CODING_RATE    7
#define LORA_TX_POWER       17        // Increased from 14 for 15km range
#define LORA_PREAMBLE       8
#define LORA_SYNC_WORD      0x12

#define MY_NODE_ID          1

// ============================================================================
// ACK/NACK CONFIGURATION
// ============================================================================
#define ACK_TIMEOUT_MS      3500      // 3.5 seconds for SF11
#define MAX_RETRIES         3         // Total 4 attempts (1 original + 3 retries)

// ============================================================================
// POWER MANAGEMENT CONFIGURATION
// ============================================================================
#define TEST_MODE true  // Set to false for production

const uint32_t SLEEP_DURATION_TEST = 30;         // 30 seconds
const uint32_t SLEEP_DURATION_PRODUCTION = 3600; // 1 hour
#define SLEEP_DURATION (TEST_MODE ? SLEEP_DURATION_TEST : SLEEP_DURATION_PRODUCTION)

const unsigned long MAX_STABILIZATION_TIME = 30000;  // 30 seconds

// ============================================================================
// SD CARD CONFIGURATION
// ============================================================================
#define SD_LOG_FILE "/LOG.CSV"
bool sd_available = false;
File f;

// ============================================================================
// CALIBRATION CONSTANTS (3-Point Linear)
// ============================================================================
const double CAL_SLOPE  = 0.038989555632;
const double CAL_OFFSET = -4884.721885;

// ============================================================================
// MEASUREMENT CONFIGURATION
// ============================================================================
const int SAMPLES_PER_READING = 20;
const float WEIGHT_STABILITY_THRESHOLD = 3.0;
const float NOISE_FILTER = 1.0;
const int MOVING_AVG_SIZE = 10;
const unsigned long WEIGHT_STABILITY_TIME = 2000;

const int DHT_SAMPLES = 5;
const float TEMP_STABILITY_THRESHOLD = 0.3;
const float HUM_STABILITY_THRESHOLD = 1.0;
const unsigned long DHT_STABILITY_TIME = 3000;
const unsigned long DHT_READ_INTERVAL = 2500;

const float HYSTERESIS_COMPENSATION = 0.98;

// ============================================================================
// LORA PACKET STRUCTURES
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
    
    uint8_t  weight_stable;
    uint8_t  dht_stable;
    uint16_t stabilization_time;
    
    uint16_t crc;
} SensorPacket;

typedef struct __attribute__((packed)) {
    uint8_t  header;       // 0x02=ACK, 0x03=NACK
    uint16_t sequence;     // Which packet we're ACKing
    uint8_t  nodeId;       // Which node sent the original packet
    uint16_t crc;          // CRC of this ACK packet
} AckPacket;

#define PKT_SENSOR_DATA  0x01
#define PKT_ACK          0x02
#define PKT_NACK         0x03

// ============================================================================
// SYSTEM STATE MACHINE
// ============================================================================
enum SystemState {
  STATE_WAKING_UP,
  STATE_MEASURING,
  STATE_LOGGING,
  STATE_TRANSMITTING,
  STATE_POWERING_DOWN,
  STATE_GOING_TO_SLEEP
};

SystemState current_state = STATE_WAKING_UP;
unsigned long state_start_time = 0;
uint32_t cycle_count = 0;
uint16_t packet_sequence = 0;

// ============================================================================
// TRANSMISSION STATISTICS
// ============================================================================
struct TxStats {
  uint32_t total_packets;
  uint32_t successful_acks;
  uint32_t timeouts;
  uint32_t nacks_received;
  uint32_t retries_used;
} tx_stats = {0, 0, 0, 0, 0};

// ============================================================================
// GLOBAL OBJECTS
// ============================================================================
HX711 scale;
DHT dhtInside(DHT_INSIDE_PIN, DHTTYPE);
DHT dhtOutside(DHT_OUTSIDE_PIN, DHTTYPE);
STM32RTC& rtc = STM32RTC::getInstance();
STM32WLx radio = new STM32WLx_Module();

// RF switch configuration
static const uint32_t rfswitch_pins[5] = {PC_3, PC_4, PC_5, RADIOLIB_NC, RADIOLIB_NC};
static const Module::RfSwitchMode_t rfswitch_table[] = {
  {STM32WLx::MODE_IDLE,  {LOW,  LOW,  LOW}},
  {STM32WLx::MODE_RX,    {HIGH, HIGH, LOW}},
  {STM32WLx::MODE_TX_LP, {HIGH, HIGH, HIGH}},
  {STM32WLx::MODE_TX_HP, {HIGH, LOW,  HIGH}},
  END_OF_MODE_TABLE,
};

// ============================================================================
// SENSOR STATE VARIABLES
// ============================================================================
float current_weight = 0.0;
float tare_offset = 0.0;
float moving_avg_buffer[MOVING_AVG_SIZE];
int moving_avg_index = 0;
bool moving_avg_filled = false;
float last_stable_weight = 0.0;
unsigned long last_weight_change_time = 0;
bool weight_is_stable = false;

DHT_Reading inside_current;
DHT_Reading outside_current;
DHT_Reading inside_last_stable;
DHT_Reading outside_last_stable;

unsigned long last_dht_read_time = 0;
unsigned long last_dht_change_time = 0;
bool dht_is_stable = false;

bool just_woke_up = true;
bool manual_mode = false;

volatile bool txDone = false;
volatile bool rxDone = false;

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
// SD CARD FUNCTIONS (keeping your working implementation)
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
  sd_available = true;
  
  f = SD.open(SD_LOG_FILE, FILE_WRITE);
  if (!f) { 
    Serial.println("[SD] Open LOG.CSV FAILED");
    sd_available = false;
    return false;
  }
  
  if (f.size() == 0) {
    f.println("timestamp,cycle,weight,temp_in,temp_out,hum_in,hum_out,weight_stable,dht_stable,stab_time,tx_result,retries");
  }
  f.flush(); 
  f.close();
  return true;
}

bool log_sensor_data(const char* tx_result, int retries_used) {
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
  f.print(cycle_count);    f.print(',');
  f.print(current_weight, 2); f.print(',');
  f.print(inside_current.temperature, 2);  f.print(',');
  f.print(outside_current.temperature, 2); f.print(',');
  f.print(inside_current.humidity, 2);     f.print(',');
  f.print(outside_current.humidity, 2);    f.print(',');
  f.print(weight_is_stable ? 1 : 0);       f.print(',');
  f.print(dht_is_stable ? 1 : 0);          f.print(',');
  f.print((millis() - state_start_time) / 1000); f.print(',');
  f.print(tx_result); f.print(',');
  f.println(retries_used);
  f.flush(); f.close();
  
  Serial.print("[SD] ✓ Logged with TX result: "); Serial.println(tx_result);
  return true;
}

// ============================================================================
// LORA INTERRUPT CALLBACKS
// ============================================================================
void setTxFlag(void) {
    txDone = true;
}

void setRxFlag(void) {
    rxDone = true;
}

// ============================================================================
// LORA SETUP
// ============================================================================
void setup_lora() {
  Serial.println("\n[LoRa] Initializing radio (TX with ACK)...");
  
  radio.setRfSwitchTable(rfswitch_pins, rfswitch_table);
  
  int state = radio.begin(LORA_FREQUENCY);
  if (state != RADIOLIB_ERR_NONE) {
    Serial.print("[LoRa] Init failed, code ");
    Serial.println(state);
    return;
  }
  
  state = radio.setTCXO(1.7);
  if (state != RADIOLIB_ERR_NONE) {
    Serial.print("[LoRa] TCXO failed, code ");
    Serial.println(state);
  }
  
  radio.setSpreadingFactor(LORA_SPREADING);
  radio.setBandwidth(LORA_BANDWIDTH);
  radio.setCodingRate(LORA_CODING_RATE);
  radio.setOutputPower(LORA_TX_POWER);
  radio.setPreambleLength(LORA_PREAMBLE);
  radio.setSyncWord(LORA_SYNC_WORD);
  radio.setCRC(true);
  
  Serial.println("[LoRa] ✓ Radio configured for 15km range");
  Serial.print("[LoRa] Freq: "); Serial.print(LORA_FREQUENCY); Serial.print(" MHz | ");
  Serial.print("SF: "); Serial.print(LORA_SPREADING); Serial.print(" | ");
  Serial.print("Power: +"); Serial.print(LORA_TX_POWER); Serial.println(" dBm");
  Serial.print("[LoRa] ACK timeout: "); Serial.print(ACK_TIMEOUT_MS); Serial.println(" ms");
  Serial.print("[LoRa] Max retries: "); Serial.println(MAX_RETRIES);
}

// ============================================================================
// ACK RECEPTION
// ============================================================================
bool wait_for_ack(uint16_t expected_sequence) {
  Serial.println("[ACK] Switching to RX mode...");
  
  // Set RX interrupt
  radio.setDio1Action(setRxFlag);
  
  // Start receiving
  int state = radio.startReceive();
  if (state != RADIOLIB_ERR_NONE) {
    Serial.print("[ACK] Start RX failed: ");
    Serial.println(state);
    return false;
  }
  
  // Wait for ACK with timeout
  rxDone = false;
  unsigned long startTime = millis();
  
  while (!rxDone && (millis() - startTime < ACK_TIMEOUT_MS)) {
    delay(1);
  }
  
  if (!rxDone) {
    Serial.println("[ACK] ⏱️ TIMEOUT - No response");
    radio.standby();
    return false;
  }
  
  // Read the ACK packet
  AckPacket ack;
  state = radio.readData((uint8_t*)&ack, sizeof(AckPacket));
  
  if (state != RADIOLIB_ERR_NONE) {
    Serial.print("[ACK] Read failed: ");
    Serial.println(state);
    return false;
  }
  
  // Verify CRC
  if (!verifyCRC_Ack(&ack)) {
    Serial.println("[ACK] ✗ CRC invalid");
    return false;
  }
  
  // Check sequence number
  if (ack.sequence != expected_sequence) {
    Serial.print("[ACK] ✗ Wrong sequence (expected ");
    Serial.print(expected_sequence);
    Serial.print(", got ");
    Serial.print(ack.sequence);
    Serial.println(")");
    return false;
  }
  
  // Check if it's ACK or NACK
  if (ack.header == PKT_ACK) {
    Serial.println("[ACK] ✓ ACK RECEIVED!");
    return true;
  } else if (ack.header == PKT_NACK) {
    Serial.println("[ACK] ✗ NACK RECEIVED (corrupted data)");
    tx_stats.nacks_received++;
    return false;
  }
  
  Serial.println("[ACK] ✗ Unknown response");
  return false;
}

// ============================================================================
// TRANSMIT WITH RETRIES
// ============================================================================
bool transmit_sensor_data() {
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║              📡 TRANSMITTING SENSOR DATA                  ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  
  SensorPacket pkt;
  memset(&pkt, 0, sizeof(SensorPacket));
  
  pkt.header = PKT_SENSOR_DATA;
  pkt.sequence = packet_sequence++;
  pkt.nodeId = MY_NODE_ID;
  pkt.timestamp = rtc.getEpoch();
  
  pkt.weight = current_weight;
  pkt.temp_inside = inside_current.temperature;
  pkt.temp_outside = outside_current.temperature;
  pkt.humidity_inside = inside_current.humidity;
  pkt.humidity_outside = outside_current.humidity;
  
  pkt.weight_stable = weight_is_stable ? 1 : 0;
  pkt.dht_stable = dht_is_stable ? 1 : 0;
  pkt.stabilization_time = (millis() - state_start_time) / 1000;
  
  pkt.crc = calculateCRC16((uint8_t*)&pkt, sizeof(SensorPacket) - 2);
  
  Serial.print("[TX] Packet #"); Serial.print(pkt.sequence);
  Serial.print(" | Weight: "); Serial.print(pkt.weight, 1); Serial.println(" g");
  
  tx_stats.total_packets++;
  int retries_used = 0;
  bool success = false;
  
  // Try sending with retries
  for (int attempt = 0; attempt <= MAX_RETRIES; attempt++) {
    if (attempt > 0) {
      Serial.print("\n[TX] 🔄 RETRY #"); Serial.print(attempt);
      Serial.print(" of "); Serial.println(MAX_RETRIES);
      retries_used++;
      tx_stats.retries_used++;
      delay(500);  // Small delay between retries
    }
    
    // Transmit packet
    Serial.print("[TX] Sending (attempt "); Serial.print(attempt + 1);
    Serial.print("/"); Serial.print(MAX_RETRIES + 1); Serial.println(")...");
    
    radio.setDio1Action(setTxFlag);
    txDone = false;
    
    int state = radio.startTransmit((uint8_t*)&pkt, sizeof(SensorPacket));
    if (state != RADIOLIB_ERR_NONE) {
      Serial.print("[TX] Start failed: "); Serial.println(state);
      continue;
    }
    
    // Wait for TX to complete
    unsigned long txStart = millis();
    while (!txDone && (millis() - txStart < 5000)) {
      delay(1);
    }
    
    if (!txDone) {
      Serial.println("[TX] TX timeout!");
      continue;
    }
    
    radio.finishTransmit();
    Serial.println("[TX] ✓ Sent!");
    
    // Wait for ACK
    if (wait_for_ack(pkt.sequence)) {
      success = true;
      tx_stats.successful_acks++;
      Serial.println("\n╔════════════════════════════════════════════════════════════╗");
      Serial.println("║              ✅ TRANSMISSION SUCCESSFUL!                  ║");
      Serial.println("╚════════════════════════════════════════════════════════════╝");
      break;
    } else {
      tx_stats.timeouts++;
      if (attempt < MAX_RETRIES) {
        Serial.println("[TX] Will retry...");
      }
    }
  }
  
  if (!success) {
    Serial.println("\n╔════════════════════════════════════════════════════════════╗");
    Serial.println("║              ⚠️ TRANSMISSION FAILED                       ║");
    Serial.println("║          All retries exhausted - giving up                ║");
    Serial.println("╚════════════════════════════════════════════════════════════╝");
  }
  
  // Log result to SD card
  log_sensor_data(success ? "ACK" : "FAIL", retries_used);
  
  // Display statistics
  Serial.println("\n[STATS] Transmission Statistics:");
  Serial.print("  Total packets: "); Serial.println(tx_stats.total_packets);
  Serial.print("  Successful: "); Serial.println(tx_stats.successful_acks);
  Serial.print("  Timeouts: "); Serial.println(tx_stats.timeouts);
  Serial.print("  NACKs: "); Serial.println(tx_stats.nacks_received);
  Serial.print("  Retries used: "); Serial.println(tx_stats.retries_used);
  
  if (tx_stats.total_packets > 0) {
    float success_rate = (float)tx_stats.successful_acks / tx_stats.total_packets * 100;
    Serial.print("  Success rate: "); Serial.print(success_rate, 1); Serial.println("%");
  }
  
  return success;
}

// ============================================================================
// [REST OF YOUR ORIGINAL FUNCTIONS - KEEPING THEM EXACTLY AS THEY WERE]
// RTC, Power Management, Weight Measurement, DHT Reading, etc.
// ============================================================================

void setup_rtc() {
  rtc.begin();
  rtc.setClockSource(STM32RTC::LSI_CLOCK);
  Serial.println("[RTC] Initialized");
}

void rtc_alarm_callback(void *data) {
  (void)data;
}

void enter_deep_sleep(uint32_t seconds) {
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║              ENTERING DEEP SLEEP MODE                      ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  Serial.flush();
  delay(100);
  
  LowPower.enableWakeupFrom(&rtc, rtc_alarm_callback);
  rtc.setAlarmEpoch(rtc.getEpoch() + seconds);
  LowPower.deepSleep();
  
  delay(10);
  just_woke_up = true;
  cycle_count++;
}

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

float moving_average(float new_value) {
  moving_avg_buffer[moving_avg_index] = new_value;
  moving_avg_index = (moving_avg_index + 1) % MOVING_AVG_SIZE;
  if (moving_avg_index == 0) moving_avg_filled = true;
  
  int count = moving_avg_filled ? MOVING_AVG_SIZE : moving_avg_index;
  float sum = 0;
  for (int i = 0; i < count; i++) sum += moving_avg_buffer[i];
  return sum / count;
}

float get_averaged_weight() {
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
  float filtered_weight = moving_average(tared_weight);
  
  if (abs(filtered_weight - current_weight) < NOISE_FILTER) return current_weight;
  return filtered_weight;
}

DHT_Reading read_dht_averaged(DHT &sensor) {
  DHT_Reading result = {0.0, 0.0, false};
  float temp_sum = 0.0, hum_sum = 0.0;
  int valid_readings = 0;
  
  for (int i = 0; i < DHT_SAMPLES; i++) {
    float temp = sensor.readTemperature();
    float hum = sensor.readHumidity();
    if (!isnan(temp) && !isnan(hum)) {
      temp_sum += temp;
      hum_sum += hum;
      valid_readings++;
    }
    if (i < DHT_SAMPLES - 1) delay(100);
  }
  
  if (valid_readings >= DHT_SAMPLES / 2) {
    result.temperature = temp_sum / valid_readings;
    result.humidity = hum_sum / valid_readings;
    result.valid = true;
  }
  return result;
}

void update_dht_readings() {
  unsigned long current_time = millis();
  if (current_time - last_dht_read_time < DHT_READ_INTERVAL) return;
  last_dht_read_time = current_time;
  inside_current = read_dht_averaged(dhtInside);
  outside_current = read_dht_averaged(dhtOutside);
}

bool check_weight_stability(float weight) {
  unsigned long current_time = millis();
  if (abs(weight - last_stable_weight) > WEIGHT_STABILITY_THRESHOLD) {
    last_stable_weight = weight;
    last_weight_change_time = current_time;
    weight_is_stable = false;
    return false;
  }
  if (current_time - last_weight_change_time >= WEIGHT_STABILITY_TIME) {
    weight_is_stable = true;
    return true;
  }
  return false;
}

bool check_dht_stability() {
  if (!inside_current.valid || !outside_current.valid) {
    dht_is_stable = false;
    return false;
  }
  unsigned long current_time = millis();
  bool temp_changed = abs(inside_current.temperature - inside_last_stable.temperature) > TEMP_STABILITY_THRESHOLD ||
                      abs(outside_current.temperature - outside_last_stable.temperature) > TEMP_STABILITY_THRESHOLD;
  bool hum_changed = abs(inside_current.humidity - inside_last_stable.humidity) > HUM_STABILITY_THRESHOLD ||
                     abs(outside_current.humidity - outside_last_stable.humidity) > HUM_STABILITY_THRESHOLD;
  
  if (temp_changed || hum_changed) {
    inside_last_stable = inside_current;
    outside_last_stable = outside_current;
    last_dht_change_time = current_time;
    dht_is_stable = false;
    return false;
  }
  if (current_time - last_dht_change_time >= DHT_STABILITY_TIME) {
    dht_is_stable = true;
    return true;
  }
  return false;
}

bool all_sensors_stable() {
  return weight_is_stable && dht_is_stable;
}

void power_up_sensors() {
  Serial.println("\n[POWER] Powering up sensors...");
  scale.begin(HX711_DOUT, HX711_SCK);
  delay(100);
  scale.power_up();
  delay(100);
  dhtInside.begin();
  dhtOutside.begin();
  delay(2000);
  Serial.println("[POWER] Sensors ready");
}

void power_down_sensors() {
  Serial.println("\n[POWER] Powering down sensors...");
  scale.power_down();
  Serial.println("[POWER] Sensors in low-power mode");
}

void wake_from_sleep() {
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║            ⚡ SYSTEM WAKE FROM DEEP SLEEP!                ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
}

void display_all_readings() {
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║            📊 SENSOR MONITORING - STABLE DATA              ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  Serial.print("  Weight: "); Serial.print(current_weight, 1); Serial.println(" g");
  Serial.print("  Temp IN: "); Serial.print(inside_current.temperature, 1); Serial.println(" °C");
  Serial.print("  Temp OUT: "); Serial.print(outside_current.temperature, 1); Serial.println(" °C");
  Serial.print("  Hum IN: "); Serial.print(inside_current.humidity, 1); Serial.println(" %");
  Serial.print("  Hum OUT: "); Serial.print(outside_current.humidity, 1); Serial.println(" %");
}

void quick_tare() {
  Serial.println("\n[TARE] Quick tare...");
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
    Serial.println("[ERROR] Not enough readings for tare");
    return;
  }
  
  float sum = 0;
  for (int i = 0; i < valid_readings; i++) sum += zero_readings[i];
  tare_offset = sum / valid_readings;
  
  moving_avg_index = 0;
  moving_avg_filled = false;
  current_weight = 0.0;
  last_stable_weight = 0.0;
  
  Serial.print("[OK] Tare: "); Serial.print(tare_offset, 2); Serial.println("g");
}

void run_state_machine() {
  unsigned long current_time = millis();
  unsigned long time_in_state = current_time - state_start_time;
  
  switch(current_state) {
    case STATE_WAKING_UP: {
      if (just_woke_up) {
        wake_from_sleep();
        just_woke_up = false;
      }
      power_up_sensors();
      weight_is_stable = false;
      dht_is_stable = false;
      moving_avg_index = 0;
      moving_avg_filled = false;
      last_weight_change_time = current_time;
      last_dht_change_time = current_time;
      Serial.println("[STATE] Measuring...");
      current_state = STATE_MEASURING;
      state_start_time = current_time;
      break;
    }
      
    case STATE_MEASURING: {
      float new_weight = get_averaged_weight();
      if (abs(new_weight - current_weight) >= NOISE_FILTER) {
        current_weight = new_weight;
      }
      check_weight_stability(current_weight);
      update_dht_readings();
      check_dht_stability();
      
      if (time_in_state % 2000 < 100) {
        Serial.print("[MEASURING] W:");
        Serial.print(weight_is_stable ? "✓" : "•");
        Serial.print(" DHT:");
        Serial.print(dht_is_stable ? "✓" : "•");
        Serial.print(" ("); Serial.print(time_in_state / 1000); Serial.println("s)");
      }
      
      if (all_sensors_stable() || time_in_state >= MAX_STABILIZATION_TIME) {
        display_all_readings();
        current_state = STATE_TRANSMITTING;
        state_start_time = current_time;
      }
      break;
    }
      
    case STATE_TRANSMITTING:
      transmit_sensor_data();
      delay(1000);
      current_state = STATE_POWERING_DOWN;
      state_start_time = current_time;
      break;
      
    case STATE_POWERING_DOWN:
      power_down_sensors();
      current_state = STATE_GOING_TO_SLEEP;
      state_start_time = current_time;
      break;
      
    case STATE_GOING_TO_SLEEP:
      if (manual_mode) {
        Serial.println("\n[MANUAL] Restarting cycle...");
        delay(2000);
        cycle_count++;
        current_state = STATE_WAKING_UP;
        just_woke_up = false;
        state_start_time = current_time;
      } else {
        enter_deep_sleep(SLEEP_DURATION);
        current_state = STATE_WAKING_UP;
        state_start_time = millis();
      }
      break;
  }
}

void setup() {
  Serial.begin(115200);
  delay(800);
  
  setup_sd_card();
  
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║   📡 SENSOR TX - ACK/NACK + Retries (15km Range)         ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  
  setup_rtc();
  LowPower.begin();
  setup_lora();
  
  Serial.println("\n[INIT] Initializing sensors...");
  power_up_sensors();
  
  Serial.println("\n[INIT] Tare (remove weight)...");
  delay(3000);
  quick_tare();
  
  Serial.println("\n[READY] System operational");
  Serial.println("Commands: 'm' = Toggle manual mode");
  
  if (cycle_count == 0) cycle_count = 1;
  current_state = STATE_MEASURING;
  state_start_time = millis();
}

void loop() {
  if (Serial.available()) {
    char cmd = Serial.read();
    if (cmd == 'm' || cmd == 'M') {
      manual_mode = !manual_mode;
      Serial.print("\n[MANUAL] ");
      Serial.println(manual_mode ? "ON" : "OFF");
    }
  }
  
  run_state_machine();
  delay(50);
}