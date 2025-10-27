/*
 * ============================================================================
 *  ESP32 Gateway - Design 1 MVP Test Implementation
 *  - SPI Slave (receives from STM32 RX)
 *  - WiFi Access Point with Web Interface
 *  - SPIFFS storage for gateway_log.csv
 * ============================================================================
 */

#include "driver/spi_slave.h"
#include <WiFi.h>
#include <DNSServer.h>
#include <WebServer.h>
#include <SPIFFS.h>
#include <ArduinoJson.h>
#include <time.h>

// ============================================================================
// SPI PIN CONFIGURATION
// ============================================================================
#define PIN_MISO  19
#define PIN_MOSI  23
#define PIN_SCK   18
#define PIN_CS    5

// ============================================================================
// WIFI CONFIGURATION
// ============================================================================
const char* AP_SSID = "BEEHIVE_RECEIVER";
const char* AP_PASSWORD = "";

DNSServer dnsServer;
WebServer webServer(80);
const byte DNS_PORT = 53;

// ============================================================================
// PACKET STRUCTURES (MUST MATCH STM32!)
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

// Extended packet with RSSI/SNR (received via SPI)
typedef struct __attribute__((packed)) {
    SensorPacket sensor_data;
    float rssi;
    float snr;
} ExtendedPacket;

#define PKT_SENSOR_DATA  0x01
#define MAX_DAILY_RECORDS 288

// ============================================================================
// GLOBAL STATE
// ============================================================================
DMA_ATTR uint8_t recvbuf[sizeof(ExtendedPacket)];
DMA_ATTR uint8_t sendbuf[sizeof(ExtendedPacket)];

SensorPacket latestPacket;
float latestRSSI = 0;
float latestSNR = 0;
bool hasLatestData = false;
uint32_t packetsReceived = 0;
uint32_t crcErrors = 0;
unsigned long lastPacketTime = 0;

String currentDate = "";
int dailyRecordCount = 0;

// ============================================================================
// CRC VALIDATION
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
// SPIFFS STORAGE
// ============================================================================
void initStorage() {
  Serial.println("\n[STORAGE] Initializing SPIFFS...");
  if (!SPIFFS.begin(true)) {
    Serial.println("[STORAGE] ✗ Mount Failed");
    return;
  }
  Serial.println("[STORAGE] ✓ Mounted");
  
  size_t totalBytes = SPIFFS.totalBytes();
  size_t usedBytes = SPIFFS.usedBytes();
  Serial.printf("[STORAGE] Total: %d KB, Used: %d KB, Free: %d KB\n", 
                totalBytes/1024, usedBytes/1024, (totalBytes-usedBytes)/1024);
  
  // Initialize gateway_log.csv if it doesn't exist
  if (!SPIFFS.exists("/gateway_log.csv")) {
    File file = SPIFFS.open("/gateway_log.csv", FILE_WRITE);
    if (file) {
      file.println("timestamp_ms,cycle_num,rssi_dBm,snr_dB,weight_g,temp_int_C,hum_int_RH");
      file.close();
      Serial.println("[STORAGE] ✓ Created gateway_log.csv");
    }
  }
}

void savePacketToFlash(SensorPacket* pkt, float rssi, float snr) {
  // Check daily limit
  if (dailyRecordCount >= MAX_DAILY_RECORDS) {
    Serial.println("[STORAGE] Daily limit reached");
    return;
  }
  
  File file = SPIFFS.open("/gateway_log.csv", FILE_APPEND);
  if (!file) {
    Serial.println("[STORAGE] ✗ Failed to open file");
    return;
  }
  
  // Write: timestamp_ms,cycle_num,rssi_dBm,snr_dB,weight_g,temp_int_C,hum_int_RH
  file.print(millis()); file.print(',');
  file.print(pkt->sequence); file.print(',');
  file.print(rssi, 1); file.print(',');
  file.print(snr, 1); file.print(',');
  file.print(pkt->weight, 1); file.print(',');
  file.print(pkt->temp_inside, 1); file.print(',');
  file.println(pkt->humidity_inside, 1);
  
  file.close();
  dailyRecordCount++;
  
  Serial.printf("[STORAGE] ✓ Saved (record %d/%d)\n", dailyRecordCount, MAX_DAILY_RECORDS);
}

String readGatewayLog() {
  if (!SPIFFS.exists("/gateway_log.csv")) {
    return "[]";
  }
  
  File file = SPIFFS.open("/gateway_log.csv", FILE_READ);
  if (!file) {
    return "[]";
  }
  
  String json = "[";
  bool first = true;
  
  // Skip header
  file.readStringUntil('\n');
  
  while (file.available()) {
    String line = file.readStringUntil('\n');
    line.trim();
    if (line.length() == 0) continue;
    
    // Parse: timestamp_ms,cycle_num,rssi_dBm,snr_dB,weight_g,temp_int_C,hum_int_RH
    int idx1 = line.indexOf(',');
    int idx2 = line.indexOf(',', idx1 + 1);
    int idx3 = line.indexOf(',', idx2 + 1);
    int idx4 = line.indexOf(',', idx3 + 1);
    int idx5 = line.indexOf(',', idx4 + 1);
    int idx6 = line.indexOf(',', idx5 + 1);
    
    if (idx1 > 0 && idx6 > 0) {
      if (!first) json += ",";
      first = false;
      
      json += "{";
      json += "\"time_ms\":" + line.substring(0, idx1) + ",";
      json += "\"cycle\":" + line.substring(idx1 + 1, idx2) + ",";
      json += "\"rssi\":" + line.substring(idx2 + 1, idx3) + ",";
      json += "\"snr\":" + line.substring(idx3 + 1, idx4) + ",";
      json += "\"weight\":" + line.substring(idx4 + 1, idx5) + ",";
      json += "\"temp_in\":" + line.substring(idx5 + 1, idx6) + ",";
      json += "\"hum_in\":" + line.substring(idx6 + 1);
      json += "}";
    }
  }
  
  json += "]";
  file.close();
  
  return json;
}

// ============================================================================
// WEB SERVER HANDLERS
// ============================================================================
const char INDEX_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>🐝 BeeHive Test Monitor</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #ffeaa7 0%, #fdcb6e 100%);
            min-height: 100vh;
            padding: 20px;
        }
        
        .container { max-width: 900px; margin: 0 auto; }
        
        .header {
            text-align: center;
            background: white;
            padding: 30px 20px;
            border-radius: 20px;
            box-shadow: 0 8px 32px rgba(0,0,0,0.1);
            margin-bottom: 20px;
        }
        
        .header h1 { color: #fdcb6e; font-size: 2.5em; margin-bottom: 10px; }
        .subtitle { color: #636e72; font-size: 1.1em; }
        
        .status-badge {
            display: inline-block;
            padding: 8px 16px;
            border-radius: 20px;
            font-weight: bold;
            margin-top: 10px;
        }
        
        .status-online { background: #00b894; color: white; }
        .status-offline { background: #d63031; color: white; }
        
        .card {
            background: white;
            border-radius: 15px;
            padding: 25px;
            margin-bottom: 20px;
            box-shadow: 0 4px 16px rgba(0,0,0,0.1);
        }
        
        .card-title {
            font-size: 1.5em;
            color: #2d3436;
            margin-bottom: 20px;
            padding-bottom: 10px;
            border-bottom: 3px solid #fdcb6e;
        }
        
        .metric-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 15px;
        }
        
        .metric {
            background: #f8f9fa;
            padding: 20px;
            border-radius: 12px;
            text-align: center;
        }
        
        .metric-icon { font-size: 2em; margin-bottom: 10px; }
        .metric-label { color: #636e72; font-size: 0.9em; margin-bottom: 8px; }
        .metric-value { color: #2d3436; font-size: 2em; font-weight: bold; }
        .metric-unit { color: #636e72; font-size: 0.7em; }
        
        .history-table {
            width: 100%;
            border-collapse: collapse;
            margin-top: 15px;
        }
        
        .history-table th {
            background: #fdcb6e;
            color: white;
            padding: 12px;
            text-align: left;
            font-weight: 600;
        }
        
        .history-table td { padding: 12px; border-bottom: 1px solid #dfe6e9; }
        .history-table tr:hover { background: #f8f9fa; }
        
        .loading {
            text-align: center;
            padding: 40px;
            color: #636e72;
            font-style: italic;
        }
        
        @media (max-width: 768px) {
            .header h1 { font-size: 2em; }
            .metric-grid { grid-template-columns: 1fr; }
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🐝 BeeHive Test Monitor</h1>
            <p class="subtitle">24-Hour System Test - Design 1 MVP</p>
            <span class="status-badge" id="statusBadge">⚪ Connecting...</span>
        </div>
        
        <div class="card">
            <div class="card-title">📊 Latest Reading</div>
            <div id="currentData" class="loading">Waiting for data...</div>
        </div>
        
        <div class="card">
            <div class="card-title">📈 Communication Log</div>
            <div id="historyData" class="loading">Loading...</div>
        </div>
    </div>
    
    <script>
        function updateStatus(online) {
            const badge = document.getElementById('statusBadge');
            badge.className = 'status-badge ' + (online ? 'status-online' : 'status-offline');
            badge.textContent = online ? '✓ Connected' : '✗ No Signal';
        }
        
        function updateCurrentData(data) {
            if (!data) {
                document.getElementById('currentData').innerHTML = 
                    '<div class="loading">No data received yet</div>';
                return;
            }
            
            const html = `
                <div class="metric-grid">
                    <div class="metric">
                        <div class="metric-icon">🏋️</div>
                        <div class="metric-label">Weight</div>
                        <div class="metric-value">
                            ${data.weight.toFixed(1)}
                            <span class="metric-unit">g</span>
                        </div>
                    </div>
                    <div class="metric">
                        <div class="metric-icon">🌡️</div>
                        <div class="metric-label">Temp (Inside)</div>
                        <div class="metric-value">
                            ${data.temp_inside.toFixed(1)}
                            <span class="metric-unit">°C</span>
                        </div>
                    </div>
                    <div class="metric">
                        <div class="metric-icon">🌡️</div>
                        <div class="metric-label">Temp (Outside)</div>
                        <div class="metric-value">
                            ${data.temp_outside.toFixed(1)}
                            <span class="metric-unit">°C</span>
                        </div>
                    </div>
                    <div class="metric">
                        <div class="metric-icon">💧</div>
                        <div class="metric-label">Humidity (In)</div>
                        <div class="metric-value">
                            ${data.humidity_inside.toFixed(1)}
                            <span class="metric-unit">%</span>
                        </div>
                    </div>
                    <div class="metric">
                        <div class="metric-icon">📶</div>
                        <div class="metric-label">RSSI</div>
                        <div class="metric-value" style="font-size: 1.5em;">
                            ${data.rssi.toFixed(1)}
                            <span class="metric-unit">dBm</span>
                        </div>
                    </div>
                    <div class="metric">
                        <div class="metric-icon">📡</div>
                        <div class="metric-label">SNR</div>
                        <div class="metric-value" style="font-size: 1.5em;">
                            ${data.snr.toFixed(1)}
                            <span class="metric-unit">dB</span>
                        </div>
                    </div>
                </div>
            `;
            
            document.getElementById('currentData').innerHTML = html;
        }
        
        function updateHistory(history) {
            if (!history || history.length === 0) {
                document.getElementById('historyData').innerHTML = 
                    '<div class="loading">No packets logged yet</div>';
                return;
            }
            
            let html = `
                <table class="history-table">
                    <thead>
                        <tr>
                            <th>Cycle</th>
                            <th>Weight (g)</th>
                            <th>Temp (°C)</th>
                            <th>RSSI (dBm)</th>
                            <th>SNR (dB)</th>
                        </tr>
                    </thead>
                    <tbody>
            `;
            
            // Show most recent 20 records
            const start = Math.max(0, history.length - 20);
            for (let i = history.length - 1; i >= start; i--) {
                const record = history[i];
                html += `
                    <tr>
                        <td>${record.cycle}</td>
                        <td>${record.weight.toFixed(1)}</td>
                        <td>${record.temp_in.toFixed(1)}</td>
                        <td style="color: ${record.rssi > -80 ? '#00b894' : '#d63031'}">
                            ${record.rssi.toFixed(1)}
                        </td>
                        <td style="color: ${record.snr > 0 ? '#00b894' : '#d63031'}">
                            ${record.snr.toFixed(1)}
                        </td>
                    </tr>
                `;
            }
            
            html += '</tbody></table>';
            html += `<p style="margin-top: 15px; color: #636e72; text-align: center;">
                Showing last 20 of ${history.length} packets
            </p>`;
            
            document.getElementById('historyData').innerHTML = html;
        }
        
        async function fetchCurrentData() {
            try {
                const response = await fetch('/api/current');
                const data = await response.json();
                if (data.available) {
                    updateCurrentData(data);
                    updateStatus(true);
                } else {
                    updateStatus(false);
                }
            } catch (error) {
                console.error('Error:', error);
                updateStatus(false);
            }
        }
        
        async function fetchHistory() {
            try {
                const response = await fetch('/api/history');
                const history = await response.json();
                updateHistory(history);
            } catch (error) {
                console.error('Error:', error);
            }
        }
        
        // Initial load
        fetchCurrentData();
        fetchHistory();
        
        // Update every 5 seconds
        setInterval(fetchCurrentData, 5000);
        setInterval(fetchHistory, 30000);
    </script>
</body>
</html>
)rawliteral";

void handleRoot() {
  webServer.send(200, "text/html", INDEX_HTML);
}

void handleApiCurrent() {
  if (!hasLatestData) {
    webServer.send(200, "application/json", "{\"available\":false}");
    return;
  }
  
  StaticJsonDocument<512> doc;
  doc["available"] = true;
  doc["weight"] = latestPacket.weight;
  doc["temp_inside"] = latestPacket.temp_inside;
  doc["temp_outside"] = latestPacket.temp_outside;
  doc["humidity_inside"] = latestPacket.humidity_inside;
  doc["humidity_outside"] = latestPacket.humidity_outside;
  doc["rssi"] = latestRSSI;
  doc["snr"] = latestSNR;
  doc["sequence"] = latestPacket.sequence;
  doc["timestamp"] = latestPacket.timestamp;
  doc["ago"] = (millis() - lastPacketTime) / 1000;
  
  String json;
  serializeJson(doc, json);
  webServer.send(200, "application/json", json);
}

void handleApiHistory() {
  String json = readGatewayLog();
  webServer.send(200, "application/json", json);
}

void handleNotFound() {
  webServer.sendHeader("Location", "http://192.168.4.1", true);
  webServer.send(302, "text/plain", "");
}

// ============================================================================
// WIFI SETUP
// ============================================================================
void setupWiFiAP() {
  Serial.println("\n[WiFi] Setting up AP...");
  
  WiFi.mode(WIFI_AP);
  WiFi.softAP(AP_SSID, AP_PASSWORD);
  
  IPAddress IP = WiFi.softAPIP();
  Serial.print("[WiFi] ✓ AP: ");
  Serial.println(AP_SSID);
  Serial.print("[WiFi] IP: ");
  Serial.println(IP);
  Serial.print("[WiFi] Password: ");
  Serial.println(AP_PASSWORD);
  
  dnsServer.start(DNS_PORT, "*", WiFi.softAPIP());
  Serial.println("[WiFi] ✓ Captive Portal DNS started");
}

void setupWebServer() {
  Serial.println("\n[WEB] Setting up server...");
  
  webServer.on("/", handleRoot);
  webServer.on("/api/current", handleApiCurrent);
  webServer.on("/api/history", handleApiHistory);
  webServer.onNotFound(handleNotFound);
  
  webServer.begin();
  Serial.println("[WEB] ✓ Server started");
  Serial.println("[WEB] Access: http://192.168.4.1");
}

// ============================================================================
// SPI SETUP
// ============================================================================
void setupSPI() {
  Serial.println("\n[SPI] Initializing Slave...");
  
  spi_bus_config_t buscfg = {
    .mosi_io_num = PIN_MOSI,
    .miso_io_num = PIN_MISO,
    .sclk_io_num = PIN_SCK,
    .quadwp_io_num = -1,
    .quadhd_io_num = -1,
    .max_transfer_sz = sizeof(ExtendedPacket),
  };
  
  spi_slave_interface_config_t slvcfg = {
    .spics_io_num = PIN_CS,
    .flags = 0,
    .queue_size = 3,
    .mode = 0,
    .post_setup_cb = nullptr,
    .post_trans_cb = nullptr
  };
  
  esp_err_t ret = spi_slave_initialize(VSPI_HOST, &buscfg, &slvcfg, SPI_DMA_CH_AUTO);
  if (ret != ESP_OK) {
    Serial.println("[SPI] ✗ Init failed!");
    while(1) delay(100);
  }
  
  Serial.println("[SPI] ✓ Initialized");
  Serial.printf("[SPI] Pins: MOSI=%d, MISO=%d, SCK=%d, CS=%d\n",
                PIN_MOSI, PIN_MISO, PIN_SCK, PIN_CS);
  
  memset(recvbuf, 0, sizeof(recvbuf));
  memset(sendbuf, 0xFF, sizeof(sendbuf));
}

// ============================================================================
// SETUP
// ============================================================================
void setup() {
  Serial.begin(115200);
  delay(1000);
  
  Serial.println("\n╔══════════════════════════════════════════════════════════════╗");
  Serial.println("║       🐝 ESP32 Gateway - 24-Hour System Test               ║");
  Serial.println("╚══════════════════════════════════════════════════════════════╝\n");
  
  // Initialize storage
  initStorage();
  
  // Setup WiFi and Web Server
  setupWiFiAP();
  setupWebServer();
  
  // Setup SPI
  setupSPI();
  
  Serial.println("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━");
  Serial.println("✓ System ready!");
  Serial.println("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━");
  Serial.println("\nTo connect:");
  Serial.println("1. Connect to WiFi: BeeHive-Monitor");
  Serial.println("2. Password: beekeeper123");
  Serial.println("3. Go to: http://192.168.4.1\n");
}

// ============================================================================
// MAIN LOOP
// ============================================================================
void loop() {
  // Handle DNS for captive portal
  dnsServer.processNextRequest();
  
  // Handle web requests
  webServer.handleClient();
  
  // Handle SPI reception
  spi_slave_transaction_t t;
  memset(&t, 0, sizeof(t));
  t.length = sizeof(ExtendedPacket) * 8;
  t.tx_buffer = sendbuf;
  t.rx_buffer = recvbuf;
  
  esp_err_t ret = spi_slave_transmit(VSPI_HOST, &t, 10 / portTICK_PERIOD_MS);
  
  if (ret == ESP_OK) {
    packetsReceived++;
    
    ExtendedPacket* extPkt = (ExtendedPacket*)recvbuf;
    SensorPacket* pkt = &extPkt->sensor_data;
    
    bool crcValid = verifyCRC(pkt);
    bool headerValid = (pkt->header == PKT_SENSOR_DATA);
    
    if (crcValid && headerValid) {
      // Store latest
      memcpy(&latestPacket, pkt, sizeof(SensorPacket));
      latestRSSI = extPkt->rssi;
      latestSNR = extPkt->snr;
      hasLatestData = true;
      lastPacketTime = millis();
      
      Serial.println("\n[RX] ✓ Packet received!");
      Serial.printf("  Cycle #%d | Weight: %.1f g\n", pkt->sequence, pkt->weight);
      Serial.printf("  Temp: %.1f°C / %.1f°C | Hum: %.1f%% / %.1f%%\n",
                    pkt->temp_inside, pkt->temp_outside,
                    pkt->humidity_inside, pkt->humidity_outside);
      Serial.printf("  RSSI: %.1f dBm | SNR: %.1f dB\n", latestRSSI, latestSNR);
      
      // Save to flash
      savePacketToFlash(pkt, latestRSSI, latestSNR);
      
    } else {
      crcErrors++;
      Serial.printf("[RX] ✗ Invalid (CRC: %s, Header: %s)\n",
                    crcValid ? "OK" : "FAIL",
                    headerValid ? "OK" : "FAIL");
    }
    
    memset(recvbuf, 0, sizeof(recvbuf));
  }
  
  delay(1);
}
