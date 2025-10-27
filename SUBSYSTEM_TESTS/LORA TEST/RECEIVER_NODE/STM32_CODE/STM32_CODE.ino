/*
 * ============================================================================
 *  BEEHIVE MONITORING RECEIVER - STM32WL55 to ESP32
 *  Receives LoRa packets and forwards to ESP32 via UART
 * ============================================================================
 */

#include <RadioLib.h>

// ===== UART CONFIGURATION =====
// STM32WL55 UART pins (adjust based on your wiring)
// TX: PA2 (or PA9)
// RX: PA3 (or PA10)
// Baud: 9600 (must match ESP32)
#define UART_BAUD       9600

// ===== LORA CONFIGURATION (Must match TX) =====
#define LORA_FREQUENCY      433.0
#define LORA_BANDWIDTH      125.0
#define LORA_SPREADING      10
#define LORA_CODING_RATE    7
#define LORA_TX_POWER       14
#define LORA_PREAMBLE       8
#define LORA_SYNC_WORD      0x12

#define MY_NODE_ID          2

// ===== PACKET STRUCTURE (Must match TX) =====
typedef struct {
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

#define PKT_SENSOR_DATA  0x01

// ===== HARDWARE SETUP =====
STM32WLx radio = new STM32WLx_Module();

static const uint32_t rfswitch_pins[] = {PC3, PC4, PC5, RADIOLIB_NC, RADIOLIB_NC};
static const Module::RfSwitchMode_t rfswitch_table[] = {
  {STM32WLx::MODE_IDLE,  {LOW,  LOW,  LOW}},
  {STM32WLx::MODE_RX,    {HIGH, HIGH, LOW}},
  {STM32WLx::MODE_TX_LP, {HIGH, HIGH, HIGH}},
  {STM32WLx::MODE_TX_HP, {HIGH, LOW,  HIGH}},
  END_OF_MODE_TABLE,
};

// ===== GLOBAL VARIABLES =====
volatile bool rxDone = false;
unsigned long packetsReceived = 0;
unsigned long packetsValid = 0;
unsigned long packetsCorrupted = 0;

// ===== CALLBACK =====
void setRxFlag(void) {
    rxDone = true;
}

// ===== CRC VALIDATION =====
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

bool validatePacket(SensorPacket *pkt) {
    uint16_t receivedCRC = pkt->crc;
    uint16_t calculatedCRC = calculateCRC16((uint8_t*)pkt, sizeof(SensorPacket) - 2);
    return (receivedCRC == calculatedCRC);
}

// ===== SEND TO ESP32 VIA UART =====
void sendToESP32(SensorPacket *pkt, float rssi, float snr) {
    // Format: JSON-like structure for easy parsing on ESP32
    // Using simple delimiter format for reliability
    
    String message = "";
    
    // Header
    message += "NODE:" + String(pkt->nodeId) + "|";
    message += "SEQ:" + String(pkt->sequence) + "|";
    
    // Weight
    message += "WEIGHT:" + String(pkt->weight, 1) + "g";
    if (pkt->weight_stable) {
        message += "(S)";
    } else {
        message += "(U)";
    }
    message += "|";
    
    // Temperature
    message += "TEMP_IN:" + String(pkt->temp_inside, 1) + "°C|";
    message += "TEMP_OUT:" + String(pkt->temp_outside, 1) + "°C|";
    message += "TEMP_DIFF:";
    float temp_diff = pkt->temp_inside - pkt->temp_outside;
    if (temp_diff > 0) message += "+";
    message += String(temp_diff, 1) + "°C|";
    
    // Humidity
    message += "HUM_IN:" + String(pkt->humidity_inside, 1) + "%|";
    message += "HUM_OUT:" + String(pkt->humidity_outside, 1) + "%|";
    message += "HUM_DIFF:";
    float hum_diff = pkt->humidity_inside - pkt->humidity_outside;
    if (hum_diff > 0) message += "+";
    message += String(hum_diff, 1) + "%|";
    
    // Signal quality
    message += "RSSI:" + String(rssi, 1) + "dBm|";
    message += "SNR:" + String(snr, 1) + "dB|";
    
    // Status
    message += "STABLE:";
    if (pkt->weight_stable && pkt->dht_stable) {
        message += "YES";
    } else {
        message += "NO";
    }
    message += "|";
    
    // Stabilization time
    message += "STAB_TIME:" + String(pkt->stabilization_time) + "s";
    
    // Send to ESP32 via UART
    Serial.println(message);
    
    // Also print to debug serial (if available)
    Serial.println("[UART->ESP32] Sent: " + message);
}

// ===== PACKET PROCESSING =====
void processPacket(SensorPacket *pkt) {
    // Get signal quality
    float rssi = radio.getRSSI();
    float snr = radio.getSNR();
    
    // Debug output on Serial
    Serial.println("\n╔══════════════════════════════════════════════╗");
    Serial.println("║        📡 PACKET RECEIVED                   ║");
    Serial.println("╠══════════════════════════════════════════════╣");
    Serial.print("║  Node: "); Serial.print(pkt->nodeId);
    Serial.print("  Seq: "); Serial.print(pkt->sequence);
    Serial.println("                       ║");
    Serial.print("║  Weight: "); Serial.print(pkt->weight, 1); 
    Serial.println(" g                        ║");
    Serial.print("║  Temp IN: "); Serial.print(pkt->temp_inside, 1);
    Serial.println(" °C                     ║");
    Serial.print("║  Temp OUT: "); Serial.print(pkt->temp_outside, 1);
    Serial.println(" °C                    ║");
    Serial.print("║  Humidity IN: "); Serial.print(pkt->humidity_inside, 1);
    Serial.println(" %                 ║");
    Serial.print("║  Humidity OUT: "); Serial.print(pkt->humidity_outside, 1);
    Serial.println(" %                ║");
    Serial.print("║  RSSI: "); Serial.print(rssi, 1);
    Serial.print(" dBm  SNR: "); Serial.print(snr, 1);
    Serial.println(" dB        ║");
    Serial.println("╚══════════════════════════════════════════════╝");
    
    // Send formatted data to ESP32
    sendToESP32(pkt, rssi, snr);
}

// ===== SETUP =====
void setup() {
    // Initialize UART for ESP32 communication
    Serial.begin(UART_BAUD);
    delay(2000);
    
    Serial.println("\n╔══════════════════════════════════════════════╗");
    Serial.println("║     🐝 BEEHIVE RX - LoRa to ESP32          ║");
    Serial.println("╚══════════════════════════════════════════════╝\n");
    
    // Configure RF switch
    radio.setRfSwitchTable(rfswitch_pins, rfswitch_table);
    
    // Initialize radio
    Serial.print("[LoRa] Initializing... ");
    int state = radio.begin(LORA_FREQUENCY);
    if (state != RADIOLIB_ERR_NONE) {
        Serial.print("FAILED! Code: ");
        Serial.println(state);
        while (true) { delay(10); }
    }
    Serial.println("OK!");
    
    // Set TCXO voltage
    state = radio.setTCXO(1.7);
    if (state != RADIOLIB_ERR_NONE) {
        Serial.print("[LoRa] TCXO failed: ");
        Serial.println(state);
    }
    
    // Configure LoRa parameters
    Serial.println("[LoRa] Configuring...");
    radio.setSpreadingFactor(LORA_SPREADING);
    radio.setBandwidth(LORA_BANDWIDTH);
    radio.setCodingRate(LORA_CODING_RATE);
    radio.setOutputPower(LORA_TX_POWER);
    radio.setPreambleLength(LORA_PREAMBLE);
    radio.setSyncWord(LORA_SYNC_WORD);
    radio.setCRC(true);
    
    // Print configuration
    Serial.println("\n[LoRa] Configuration:");
    Serial.print("  Freq: "); Serial.print(LORA_FREQUENCY); Serial.println(" MHz");
    Serial.print("  SF: "); Serial.println(LORA_SPREADING);
    Serial.print("  BW: "); Serial.print(LORA_BANDWIDTH); Serial.println(" kHz");
    Serial.print("  CR: 4/"); Serial.println(LORA_CODING_RATE);
    
    Serial.println("\n[UART] Configuration:");
    Serial.print("  Baud: "); Serial.println(UART_BAUD);
    Serial.println("  Format: Pipe-delimited");
    
    // Set interrupt
    radio.setDio1Action(setRxFlag);
    
    // Start listening
    Serial.print("\n[LoRa] Starting receiver... ");
    state = radio.startReceive();
    if (state != RADIOLIB_ERR_NONE) {
        Serial.print("FAILED! Code: ");
        Serial.println(state);
        while (true) { delay(10); }
    }
    Serial.println("OK!");
    
    Serial.println("\n🎧 Listening for beehive data...");
    Serial.println("📤 Forwarding to ESP32 via UART\n");
}

// ===== MAIN LOOP =====
void loop() {
    if (rxDone) {
        rxDone = false;
        packetsReceived++;
        
        SensorPacket pkt;
        int state = radio.readData((uint8_t*)&pkt, sizeof(SensorPacket));
        
        if (state == RADIOLIB_ERR_NONE) {
            // Validate CRC
            if (!validatePacket(&pkt)) {
                Serial.println("\n[RX] ❌ CRC FAILED!");
                Serial.println("[UART->ESP32] ERROR:CRC_FAILED");
                packetsCorrupted++;
            } else if (pkt.header != PKT_SENSOR_DATA) {
                Serial.println("\n[RX] ⚠ Unknown packet type");
            } else {
                // Valid packet - process and send to ESP32
                packetsValid++;
                processPacket(&pkt);
                
                // Statistics
                Serial.print("\n[Stats] Total: ");
                Serial.print(packetsReceived);
                Serial.print(" | Valid: ");
                Serial.print(packetsValid);
                Serial.print(" | Corrupt: ");
                Serial.println(packetsCorrupted);
                Serial.println();
            }
        } else if (state == RADIOLIB_ERR_CRC_MISMATCH) {
            Serial.println("\n[RX] ❌ LoRa CRC error!");
            Serial.println("[UART->ESP32] ERROR:LORA_CRC");
            packetsCorrupted++;
        } else {
            Serial.print("\n[RX] Read failed: ");
            Serial.println(state);
        }
        
        // Resume listening
        radio.startReceive();
    }
    
    delay(10);
}