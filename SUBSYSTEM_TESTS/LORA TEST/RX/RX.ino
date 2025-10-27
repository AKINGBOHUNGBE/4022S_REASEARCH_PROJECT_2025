/*
 * ============================================================================
 *  STM32WL55 LoRa RECEIVER with ACK/NACK → SPI Gateway to ESP32
 *  15km Range Optimized
 * ============================================================================
 */

#include <RadioLib.h>
#include <SPI.h>

// ============================================================================
// SPI PIN CONFIGURATION (same as your SD card setup)
// ============================================================================
#define CS_PIN   PA4
#define MOSI_PIN PB5
#define MISO_PIN PB4
#define SCK_PIN  PB3

// ============================================================================
// LORA CONFIGURATION (MUST MATCH TRANSMITTER - 15KM OPTIMIZED!)
// ============================================================================
#define LORA_FREQUENCY      433.0
#define LORA_BANDWIDTH      125.0
#define LORA_SPREADING      11        // Optimized for 15km
#define LORA_CODING_RATE    7
#define LORA_TX_POWER       17        // For ACK transmission
#define LORA_PREAMBLE       8
#define LORA_SYNC_WORD      0x12

// ============================================================================
// LORA PACKET STRUCTURES (MUST MATCH TRANSMITTER EXACTLY!)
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

// RF switch configuration (same as TX)
static const uint32_t rfswitch_pins[5] = {PC_3, PC_4, PC_5, RADIOLIB_NC, RADIOLIB_NC};
static const Module::RfSwitchMode_t rfswitch_table[] = {
  {STM32WLx::MODE_IDLE,  {LOW,  LOW,  LOW}},
  {STM32WLx::MODE_RX,    {HIGH, HIGH, LOW}},
  {STM32WLx::MODE_TX_LP, {HIGH, HIGH, HIGH}},
  {STM32WLx::MODE_TX_HP, {HIGH, LOW,  HIGH}},
  END_OF_MODE_TABLE,
};

// Receive buffer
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
  Serial.print(is_ack ? "ACK" : "NACK");
  Serial.print(" for packet #");
  Serial.println(sequence);
  
  // Switch to TX mode
  radio.setDio1Action(setAckTxFlag);
  ackTxDone = false;
  
  int state = radio.startTransmit((uint8_t*)&ack, sizeof(AckPacket));
  if (state != RADIOLIB_ERR_NONE) {
    Serial.print("[ACK] TX start failed: ");
    Serial.println(state);
    return;
  }
  
  // Wait for TX to complete (max 2 seconds)
  unsigned long startTime = millis();
  while (!ackTxDone && (millis() - startTime < 2000)) {
    delay(1);
  }
  
  if (!ackTxDone) {
    Serial.println("[ACK] ⚠️ TX timeout");
  } else {
    radio.finishTransmit();
    Serial.print("[ACK] ✓ ");
    Serial.print(is_ack ? "ACK" : "NACK");
    Serial.println(" sent!");
    
    if (is_ack) {
      rx_stats.acks_sent++;
    } else {
      rx_stats.nacks_sent++;
    }
  }
  
  // Back to RX mode
  radio.setDio1Action(setRxFlag);
  radio.startReceive();
}

// ============================================================================
// LORA SETUP
// ============================================================================
void setup_lora() {
  Serial.println("\n[LoRa] Initializing radio in RX mode (with ACK)...");
  
  radio.setRfSwitchTable(rfswitch_pins, rfswitch_table);
  
  int state = radio.begin(LORA_FREQUENCY);
  if (state != RADIOLIB_ERR_NONE) {
    Serial.print("[LoRa] Init failed, code ");
    Serial.println(state);
    while(1);
  }
  
  state = radio.setTCXO(1.7);
  if (state != RADIOLIB_ERR_NONE) {
    Serial.print("[LoRa] TCXO failed, code ");
    Serial.println(state);
  }
  
  // Configure radio (MUST MATCH TX!)
  radio.setSpreadingFactor(LORA_SPREADING);
  radio.setBandwidth(LORA_BANDWIDTH);
  radio.setCodingRate(LORA_CODING_RATE);
  radio.setOutputPower(LORA_TX_POWER);
  radio.setPreambleLength(LORA_PREAMBLE);
  radio.setSyncWord(LORA_SYNC_WORD);
  radio.setCRC(true);
  
  // Set interrupt for RX
  radio.setDio1Action(setRxFlag);
  
  Serial.println("[LoRa] ✓ Radio configured for 15km range");
  Serial.print("[LoRa] Freq: "); Serial.print(LORA_FREQUENCY); Serial.print(" MHz | ");
  Serial.print("SF: "); Serial.print(LORA_SPREADING); Serial.print(" | ");
  Serial.print("Power: +"); Serial.print(LORA_TX_POWER); Serial.println(" dBm");
  Serial.print("[LoRa] Packet size: "); Serial.print(sizeof(SensorPacket)); Serial.println(" bytes");
  Serial.print("[LoRa] ACK size: "); Serial.print(sizeof(AckPacket)); Serial.println(" bytes");
  
  // Start listening
  state = radio.startReceive();
  if (state != RADIOLIB_ERR_NONE) {
    Serial.print("[LoRa] Start RX failed: ");
    Serial.println(state);
    while(1);
  }
  Serial.println("[LoRa] 📡 Listening for packets...\n");
}

// ============================================================================
// SPI SETUP (same as SD card example)
// ============================================================================
void setup_spi() {
  Serial.println("\n[SPI] Initializing SPI Master...");
  
  // Configure CS pin
  pinMode(CS_PIN, OUTPUT);
  digitalWrite(CS_PIN, HIGH);  // CS idle high
  
  // Map SPI to PB3/4/5 - same as SD card example
  SPI.setSCLK(SCK_PIN);
  SPI.setMISO(MISO_PIN);
  SPI.setMOSI(MOSI_PIN);
  
  // Initialize SPI - mode 0, 1 MHz for stability
  SPI.begin();
  SPI.beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));
  
  Serial.println("[SPI] ✓ SPI Master initialized on PB3/4/5");
  Serial.println("[SPI] CS pin: PA4");
  Serial.println("[SPI] Ready to forward packets to ESP32\n");
}

// ============================================================================
// SEND PACKET TO ESP32 VIA SPI
// ============================================================================
void sendPacketToESP32(SensorPacket* pkt) {
  // Pull CS low to start transaction
  digitalWrite(CS_PIN, LOW);
  delayMicroseconds(10);
  
  // Send packet byte by byte
  uint8_t* data = (uint8_t*)pkt;
  for (size_t i = 0; i < sizeof(SensorPacket); i++) {
    SPI.transfer(data[i]);
  }
  
  delayMicroseconds(10);
  // Pull CS high to end transaction
  digitalWrite(CS_PIN, HIGH);
  
  delay(10);  // Small delay after transaction
  
  Serial.println("[SPI] ✓ Packet forwarded to ESP32");
}

// ============================================================================
// DISPLAY RECEIVED PACKET
// ============================================================================
void displayPacket(SensorPacket* pkt) {
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║            📡 LoRa PACKET RECEIVED!                        ║");
  Serial.println("╠════════════════════════════════════════════════════════════╣");
  Serial.print("║  Packet #"); Serial.print(pkt->sequence);
  Serial.print(" from Node "); Serial.print(pkt->nodeId);
  Serial.println("                         ║");
  Serial.println("╟────────────────────────────────────────────────────────────╢");
  Serial.print("║  🏋️  Weight: "); Serial.print(pkt->weight, 1); Serial.print(" g");
  Serial.println(pkt->weight_stable ? "  ✓ STABLE           ║" : "  ⚠ UNSTABLE        ║");
  Serial.print("║  🌡️  Temp IN:  "); Serial.print(pkt->temp_inside, 1); Serial.println(" °C                    ║");
  Serial.print("║      Temp OUT: "); Serial.print(pkt->temp_outside, 1); Serial.println(" °C                    ║");
  Serial.print("║  💧 Hum IN:  "); Serial.print(pkt->humidity_inside, 1); Serial.println(" %                      ║");
  Serial.print("║      Hum OUT: "); Serial.print(pkt->humidity_outside, 1); Serial.println(" %                     ║");
  Serial.println("╟────────────────────────────────────────────────────────────╢");
  Serial.print("║  Timestamp: "); Serial.print(pkt->timestamp); Serial.println(" s                  ║");
  Serial.print("║  Stabilization: "); Serial.print(pkt->stabilization_time); Serial.println(" s                     ║");
  
  // Get RSSI and SNR from last packet
  float rssi = radio.getRSSI();
  float snr = radio.getSNR();
  Serial.print("║  📶 RSSI: "); Serial.print(rssi, 1); Serial.println(" dBm                        ║");
  Serial.print("║      SNR:  "); Serial.print(snr, 1); Serial.println(" dB                          ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
}

// ============================================================================
// DISPLAY STATISTICS
// ============================================================================
void displayStats() {
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║              📊 RECEIVER STATISTICS                        ║");
  Serial.println("╠════════════════════════════════════════════════════════════╣");
  Serial.print("║  Total packets received: "); 
  Serial.print(rx_stats.total_received);
  Serial.println("                            ║");
  Serial.print("║  CRC valid:              "); 
  Serial.print(rx_stats.crc_valid);
  Serial.println("                            ║");
  Serial.print("║  CRC invalid:            "); 
  Serial.print(rx_stats.crc_invalid);
  Serial.println("                            ║");
  Serial.print("║  ACKs sent:              "); 
  Serial.print(rx_stats.acks_sent);
  Serial.println("                            ║");
  Serial.print("║  NACKs sent:             "); 
  Serial.print(rx_stats.nacks_sent);
  Serial.println("                            ║");
  
  if (rx_stats.total_received > 0) {
    float success_rate = (float)rx_stats.crc_valid / rx_stats.total_received * 100;
    Serial.print("║  Success rate:           ");
    Serial.print(success_rate, 1);
    Serial.println(" %                         ║");
  }
  Serial.println("╚════════════════════════════════════════════════════════════╝\n");
}

// ============================================================================
// SETUP
// ============================================================================
void setup() {
  Serial.begin(115200);
  delay(1000);
  
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║   📡 STM32WL55 LoRa RX (ACK/NACK) → ESP32 SPI Gateway     ║");
  Serial.println("╠════════════════════════════════════════════════════════════╣");
  Serial.println("║  15km Range with Automatic Acknowledgment                 ║");
  Serial.println("║  Powered by ESP32 - Low power RX only                     ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  
  setup_spi();
  setup_lora();
  
  Serial.println("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━");
  Serial.println("Commands:");
  Serial.println("  's' = Show statistics");
  Serial.println("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━");
  Serial.println("✓ System ready - listening for LoRa packets...");
  Serial.println("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n");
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
  
  // Check if packet was received
  if (packetReceived) {
    packetReceived = false;
    rx_stats.total_received++;
    
    Serial.println("\n[RX] 📥 Packet received! Processing...");
    
    // Read the packet
    int state = radio.readData((uint8_t*)&receivedPacket, sizeof(SensorPacket));
    
    if (state == RADIOLIB_ERR_NONE) {
      // Verify CRC
      bool crcValid = verifyCRC(&receivedPacket);
      
      if (crcValid && receivedPacket.header == PKT_SENSOR_DATA) {
        rx_stats.crc_valid++;
        
        Serial.println("[RX] ✓ Packet valid!");
        
        // Display on STM32 serial
        displayPacket(&receivedPacket);
        
        // Send ACK
        send_ack(receivedPacket.sequence, receivedPacket.nodeId, true);
        
        // Forward to ESP32 via SPI
        sendPacketToESP32(&receivedPacket);
        
      } else {
        rx_stats.crc_invalid++;
        Serial.println("[RX] ✗ Packet invalid (CRC failed or wrong header)");
        
        // Send NACK
        if (receivedPacket.header == PKT_SENSOR_DATA) {
          send_ack(receivedPacket.sequence, receivedPacket.nodeId, false);
        }
      }
      
    } else if (state == RADIOLIB_ERR_CRC_MISMATCH) {
      rx_stats.crc_invalid++;
      Serial.println("[RX] ✗ RadioLib CRC error");
      // Can't send NACK if we can't read the packet properly
    } else {
      Serial.print("[RX] ⚠️ Read failed, code: ");
      Serial.println(state);
    }
    
    // Start listening again (handled automatically after ACK/NACK)
  }
  
  delay(10);
}