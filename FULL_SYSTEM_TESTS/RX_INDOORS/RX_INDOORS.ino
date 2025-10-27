/*
 * ============================================================================
 *  BEEHIVE MONITORING RX - Design 1 MVP Test Implementation
 *  Receives LoRa packets and forwards to ESP32 via SPI
 *  Logs RSSI/SNR to ESP32 flash via gateway_log.csv
 * ============================================================================
 */

#include <RadioLib.h>
#include <SPI.h>

// ============================================================================
// SPI PIN CONFIGURATION
// ============================================================================
#define CS_PIN   PA4
#define MOSI_PIN PB5
#define MISO_PIN PB4
#define SCK_PIN  PB3

// ============================================================================
// LORA CONFIGURATION (MUST MATCH TX!)
// ============================================================================
#define LORA_FREQUENCY      433.0
#define LORA_BANDWIDTH      125.0
#define LORA_SPREADING      11
#define LORA_CODING_RATE    7
#define LORA_TX_POWER       17
#define LORA_PREAMBLE       8
#define LORA_SYNC_WORD      0x12

// ============================================================================
// PACKET STRUCTURES (MUST MATCH TX!)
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
// RECEPTION STATISTICS
// ============================================================================
struct RxStats {
  uint32_t total_received;
  uint32_t crc_valid;
  uint32_t crc_invalid;
  uint32_t acks_sent;
  uint32_t nacks_sent;
} rx_stats = {0, 0, 0, 0, 0};

// ============================================================================
// GLOBAL OBJECTS
// ============================================================================
STM32WLx radio = new STM32WLx_Module();

static const uint32_t rfswitch_pins[5] = {PC_3, PC_4, PC_5, RADIOLIB_NC, RADIOLIB_NC};
static const Module::RfSwitchMode_t rfswitch_table[] = {
  {STM32WLx::MODE_IDLE,  {LOW,  LOW,  LOW}},
  {STM32WLx::MODE_RX,    {HIGH, HIGH, LOW}},
  {STM32WLx::MODE_TX_LP, {HIGH, HIGH, HIGH}},
  {STM32WLx::MODE_TX_HP, {HIGH, LOW,  HIGH}},
  END_OF_MODE_TABLE,
};

SensorPacket receivedPacket;
volatile bool packetReceived = false;
volatile bool ackTxDone = false;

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

bool verifyCRC(SensorPacket* pkt) {
  uint16_t receivedCRC = pkt->crc;
  uint16_t calculatedCRC = calculateCRC16((uint8_t*)pkt, sizeof(SensorPacket) - 2);
  return (receivedCRC == calculatedCRC);
}

// ============================================================================
// LORA INTERRUPT CALLBACKS
// ============================================================================
void setRxFlag(void) {
  packetReceived = true;
}

void setAckTxFlag(void) {
  ackTxDone = true;
}

// ============================================================================
// SEND ACK OR NACK
// ============================================================================
void send_ack(uint16_t sequence, uint8_t nodeId, bool is_ack) {
  AckPacket ack;
  memset(&ack, 0, sizeof(AckPacket));
  
  ack.header = is_ack ? PKT_ACK : PKT_NACK;
  ack.sequence = sequence;
  ack.nodeId = nodeId;
  ack.crc = calculateCRC16((uint8_t*)&ack, sizeof(AckPacket) - 2);
  
  Serial.print("[ACK] Sending ");
  Serial.println(is_ack ? "ACK" : "NACK");
  
  radio.setDio1Action(setAckTxFlag);
  ackTxDone = false;
  
  int state = radio.startTransmit((uint8_t*)&ack, sizeof(AckPacket));
  if (state != RADIOLIB_ERR_NONE) {
    Serial.println("[ACK] TX failed");
    return;
  }
  
  unsigned long startTime = millis();
  while (!ackTxDone && (millis() - startTime < 2000)) {
    delay(1);
  }
  
  if (ackTxDone) {
    radio.finishTransmit();
    Serial.println("[ACK] ✓ Sent");
    
    if (is_ack) {
      rx_stats.acks_sent++;
    } else {
      rx_stats.nacks_sent++;
    }
  }
  
  // Back to RX
  radio.setDio1Action(setRxFlag);
  radio.startReceive();
}

// ============================================================================
// LORA SETUP
// ============================================================================
void setup_lora() {
  Serial.println("\n[LoRa] Initializing RX...");
  
  radio.setRfSwitchTable(rfswitch_pins, rfswitch_table);
  
  int state = radio.begin(LORA_FREQUENCY);
  if (state != RADIOLIB_ERR_NONE) {
    Serial.print("[LoRa] Init failed: ");
    Serial.println(state);
    while(1);
  }
  
  radio.setTCXO(1.7);
  radio.setSpreadingFactor(LORA_SPREADING);
  radio.setBandwidth(LORA_BANDWIDTH);
  radio.setCodingRate(LORA_CODING_RATE);
  radio.setOutputPower(LORA_TX_POWER);
  radio.setPreambleLength(LORA_PREAMBLE);
  radio.setSyncWord(LORA_SYNC_WORD);
  radio.setCRC(true);
  
  radio.setDio1Action(setRxFlag);
  
  Serial.println("[LoRa] ✓ Configured");
  Serial.print("[LoRa] SF: ");
  Serial.print(LORA_SPREADING);
  Serial.print(" | Power: +");
  Serial.print(LORA_TX_POWER);
  Serial.println(" dBm");
  
  state = radio.startReceive();
  if (state != RADIOLIB_ERR_NONE) {
    Serial.println("[LoRa] Start RX failed");
    while(1);
  }
  
  Serial.println("[LoRa] 📡 Listening...\n");
}

// ============================================================================
// SPI SETUP
// ============================================================================
void setup_spi() {
  Serial.println("\n[SPI] Initializing Master...");
  
  pinMode(CS_PIN, OUTPUT);
  digitalWrite(CS_PIN, HIGH);
  
  SPI.setSCLK(SCK_PIN);
  SPI.setMISO(MISO_PIN);
  SPI.setMOSI(MOSI_PIN);
  SPI.begin();
  SPI.beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));
  
  Serial.println("[SPI] ✓ Initialized");
}

// ============================================================================
// SEND PACKET TO ESP32 VIA SPI
// ============================================================================
void sendPacketToESP32(SensorPacket* pkt, float rssi, float snr) {
  digitalWrite(CS_PIN, LOW);
  delayMicroseconds(10);
  
  // Send packet
  uint8_t* data = (uint8_t*)pkt;
  for (size_t i = 0; i < sizeof(SensorPacket); i++) {
    SPI.transfer(data[i]);
  }
  
  // Send RSSI (as 4 bytes float)
  uint8_t* rssi_bytes = (uint8_t*)&rssi;
  for (size_t i = 0; i < 4; i++) {
    SPI.transfer(rssi_bytes[i]);
  }
  
  // Send SNR (as 4 bytes float)
  uint8_t* snr_bytes = (uint8_t*)&snr;
  for (size_t i = 0; i < 4; i++) {
    SPI.transfer(snr_bytes[i]);
  }
  
  delayMicroseconds(10);
  digitalWrite(CS_PIN, HIGH);
  
  delay(10);
  
  Serial.println("[SPI] ✓ Forwarded to ESP32");
}

// ============================================================================
// DISPLAY PACKET
// ============================================================================
void displayPacket(SensorPacket* pkt, float rssi, float snr) {
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║            📡 PACKET RECEIVED!                             ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  Serial.print("  Packet #");
  Serial.print(pkt->sequence);
  Serial.print(" from Node ");
  Serial.println(pkt->nodeId);
  Serial.print("  Weight: ");
  Serial.print(pkt->weight, 1);
  Serial.println(" g");
  Serial.print("  Temp IN: ");
  Serial.print(pkt->temp_inside, 1);
  Serial.print("°C | OUT: ");
  Serial.print(pkt->temp_outside, 1);
  Serial.println("°C");
  Serial.print("  Hum IN: ");
  Serial.print(pkt->humidity_inside, 1);
  Serial.print("% | OUT: ");
  Serial.print(pkt->humidity_outside, 1);
  Serial.println("%");
  Serial.print("  RSSI: ");
  Serial.print(rssi, 1);
  Serial.print(" dBm | SNR: ");
  Serial.print(snr, 1);
  Serial.println(" dB");
  Serial.println("────────────────────────────────────────────────────────────");
}

// ============================================================================
// DISPLAY STATISTICS
// ============================================================================
void displayStats() {
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║              📊 RECEIVER STATISTICS                        ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  Serial.print("  Total received: ");
  Serial.println(rx_stats.total_received);
  Serial.print("  CRC valid: ");
  Serial.println(rx_stats.crc_valid);
  Serial.print("  CRC invalid: ");
  Serial.println(rx_stats.crc_invalid);
  Serial.print("  ACKs sent: ");
  Serial.println(rx_stats.acks_sent);
  Serial.print("  NACKs sent: ");
  Serial.println(rx_stats.nacks_sent);
  
  if (rx_stats.total_received > 0) {
    float success_rate = (float)rx_stats.crc_valid / rx_stats.total_received * 100;
    Serial.print("  Success rate: ");
    Serial.print(success_rate, 1);
    Serial.println("%");
  }
  Serial.println("────────────────────────────────────────────────────────────\n");
}

// ============================================================================
// SETUP
// ============================================================================
void setup() {
  Serial.begin(115200);
  delay(1000);
  
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║   📡 BEEHIVE MONITORING RX - 24-Hour System Test         ║");
  Serial.println("║              LoRa → ESP32 SPI Gateway                     ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  
  setup_spi();
  setup_lora();
  
  Serial.println("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━");
  Serial.println("Commands: 's' = Show statistics");
  Serial.println("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━");
  Serial.println("✓ System ready - listening for packets...\n");
}

// ============================================================================
// MAIN LOOP
// ============================================================================
void loop() {
  // Handle serial commands
  if (Serial.available()) {
    char cmd = Serial.read();
    if (cmd == 's' || cmd == 'S') {
      displayStats();
    }
  }
  
  // Check for received packet
  if (packetReceived) {
    packetReceived = false;
    rx_stats.total_received++;
    
    Serial.println("\n[RX] 📥 Packet detected!");
    
    int state = radio.readData((uint8_t*)&receivedPacket, sizeof(SensorPacket));
    
    if (state == RADIOLIB_ERR_NONE) {
      // Get RSSI and SNR
      float rssi = radio.getRSSI();
      float snr = radio.getSNR();
      
      bool crcValid = verifyCRC(&receivedPacket);
      bool headerValid = (receivedPacket.header == PKT_SENSOR_DATA);
      
      if (crcValid && headerValid) {
        rx_stats.crc_valid++;
        
        Serial.println("[RX] ✓ Packet valid");
        displayPacket(&receivedPacket, rssi, snr);
        
        // Send ACK
        send_ack(receivedPacket.sequence, receivedPacket.nodeId, true);
        
        // Forward to ESP32
        sendPacketToESP32(&receivedPacket, rssi, snr);
        
      } else {
        rx_stats.crc_invalid++;
        Serial.println("[RX] ✗ Packet invalid");
        
        if (receivedPacket.header == PKT_SENSOR_DATA) {
          send_ack(receivedPacket.sequence, receivedPacket.nodeId, false);
        }
      }
      
    } else if (state == RADIOLIB_ERR_CRC_MISMATCH) {
      rx_stats.crc_invalid++;
      Serial.println("[RX] ✗ CRC error");
    } else {
      Serial.print("[RX] ⚠ Read failed: ");
      Serial.println(state);
    }
  }
  
  delay(10);
}