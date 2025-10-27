/*
 * ============================================================================
 *  ESP32 LoRa Gateway with WiFi Captive Portal
 *  - SPI Slave (receives from STM32)
 *  - WiFi Access Point with Captive Portal
 *  - Flash Storage for Daily Logs
 *  - Beautiful Web Interface for Beekeepers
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
const char* AP_SSID = "BEE";
const char* AP_PASSWORD = "";  // Change as needed

// Captive Portal
DNSServer dnsServer;
WebServer webServer(80);
const byte DNS_PORT = 53;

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
    
    uint8_t  weight_stable;
    uint8_t  dht_stable;
    uint16_t stabilization_time;
    
    uint16_t crc;
} SensorPacket;

#define PKT_SENSOR_DATA  0x01
#define MAX_DAILY_RECORDS 288  // 24h × 12 readings/hour = 288 max

// ============================================================================
// GLOBAL STATE
// ============================================================================
DMA_ATTR uint8_t recvbuf[sizeof(SensorPacket)];
DMA_ATTR uint8_t sendbuf[sizeof(SensorPacket)];

SensorPacket latestPacket;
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
// FLASH STORAGE FUNCTIONS
// ============================================================================
void initStorage() {
  Serial.println("\n[STORAGE] Initializing SPIFFS...");
  if (!SPIFFS.begin(true)) {
    Serial.println("[STORAGE] ✗ SPIFFS Mount Failed");
    return;
  }
  Serial.println("[STORAGE] ✓ SPIFFS Mounted");
  
  // Show storage info
  size_t totalBytes = SPIFFS.totalBytes();
  size_t usedBytes = SPIFFS.usedBytes();
  Serial.printf("[STORAGE] Total: %d KB, Used: %d KB, Free: %d KB\n", 
                totalBytes/1024, usedBytes/1024, (totalBytes-usedBytes)/1024);
}

String getTodayFilename() {
  time_t now;
  struct tm timeinfo;
  time(&now);
  localtime_r(&now, &timeinfo);
  
  char filename[32];
  strftime(filename, sizeof(filename), "/log_%Y%m%d.txt", &timeinfo);
  return String(filename);
}

String getCurrentDate() {
  time_t now;
  struct tm timeinfo;
  time(&now);
  localtime_r(&now, &timeinfo);
  
  char dateStr[16];
  strftime(dateStr, sizeof(dateStr), "%Y-%m-%d", &timeinfo);
  return String(dateStr);
}

String getCurrentTime() {
  time_t now;
  struct tm timeinfo;
  time(&now);
  localtime_r(&now, &timeinfo);
  
  char timeStr[16];
  strftime(timeStr, sizeof(timeStr), "%H:%M:%S", &timeinfo);
  return String(timeStr);
}

void savePacketToFlash(SensorPacket* pkt) {
  String filename = getTodayFilename();
  String newDate = getCurrentDate();
  
  // Check if date changed (new day)
  if (currentDate != newDate) {
    currentDate = newDate;
    dailyRecordCount = 0;
    Serial.println("[STORAGE] New day detected, starting fresh log");
  }
  
  // Limit daily records to prevent filling flash
  if (dailyRecordCount >= MAX_DAILY_RECORDS) {
    Serial.println("[STORAGE] Daily record limit reached, skipping save");
    return;
  }
  
  File file = SPIFFS.open(filename, FILE_APPEND);
  if (!file) {
    Serial.println("[STORAGE] ✗ Failed to open file for writing");
    return;
  }
  
  // Write CSV format: timestamp,weight,temp_in,temp_out,hum_in,hum_out,stable
  String timeStr = getCurrentTime();
  file.printf("%s,%.1f,%.1f,%.1f,%.1f,%.1f,%d\n",
              timeStr.c_str(),
              pkt->weight,
              pkt->temp_inside,
              pkt->temp_outside,
              pkt->humidity_inside,
              pkt->humidity_outside,
              (pkt->weight_stable && pkt->dht_stable) ? 1 : 0);
  
  file.close();
  dailyRecordCount++;
  Serial.printf("[STORAGE] ✓ Saved to %s (record %d/%d)\n", 
                filename.c_str(), dailyRecordCount, MAX_DAILY_RECORDS);
}

String readTodayLog() {
  String filename = getTodayFilename();
  
  if (!SPIFFS.exists(filename)) {
    return "[]";  // Empty array
  }
  
  File file = SPIFFS.open(filename, FILE_READ);
  if (!file) {
    return "[]";
  }
  
  // Build JSON array
  String json = "[";
  bool first = true;
  
  while (file.available()) {
    String line = file.readStringUntil('\n');
    line.trim();
    if (line.length() == 0) continue;
    
    // Parse CSV: time,weight,temp_in,temp_out,hum_in,hum_out,stable
    int idx1 = line.indexOf(',');
    int idx2 = line.indexOf(',', idx1 + 1);
    int idx3 = line.indexOf(',', idx2 + 1);
    int idx4 = line.indexOf(',', idx3 + 1);
    int idx5 = line.indexOf(',', idx4 + 1);
    int idx6 = line.indexOf(',', idx5 + 1);
    
    if (idx1 > 0 && idx2 > 0 && idx3 > 0 && idx4 > 0 && idx5 > 0 && idx6 > 0) {
      if (!first) json += ",";
      first = false;
      
      json += "{";
      json += "\"time\":\"" + line.substring(0, idx1) + "\",";
      json += "\"weight\":" + line.substring(idx1 + 1, idx2) + ",";
      json += "\"temp_in\":" + line.substring(idx2 + 1, idx3) + ",";
      json += "\"temp_out\":" + line.substring(idx3 + 1, idx4) + ",";
      json += "\"hum_in\":" + line.substring(idx4 + 1, idx5) + ",";
      json += "\"hum_out\":" + line.substring(idx5 + 1, idx6) + ",";
      json += "\"stable\":" + line.substring(idx6 + 1);
      json += "}";
    }
  }
  
  json += "]";
  file.close();
  
  return json;
}

void cleanOldLogs() {
  // Delete logs older than 7 days
  Serial.println("[STORAGE] Cleaning old logs...");
  File root = SPIFFS.open("/");
  File file = root.openNextFile();
  int deleted = 0;
  
  while (file) {
    String filename = file.name();
    if (filename.startsWith("/log_") && filename.endsWith(".txt")) {
      // Extract date from filename
      String dateStr = filename.substring(5, 13);  // YYYYMMDD
      // Simple check: if not today's file, consider deleting old ones
      // For simplicity, keep only today's file
      String todayFile = getTodayFilename();
      if (filename != todayFile) {
        SPIFFS.remove(filename);
        Serial.printf("[STORAGE] Deleted old log: %s\n", filename.c_str());
        deleted++;
      }
    }
    file = root.openNextFile();
  }
  
  if (deleted > 0) {
    Serial.printf("[STORAGE] Cleaned %d old log files\n", deleted);
  }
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
    <title>🐝 BeeHive Monitor</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #ffeaa7 0%, #fdcb6e 100%);
            min-height: 100vh;
            padding: 20px;
        }
        
        .container {
            max-width: 900px;
            margin: 0 auto;
        }
        
        .header {
            text-align: center;
            background: white;
            padding: 30px 20px;
            border-radius: 20px;
            box-shadow: 0 8px 32px rgba(0,0,0,0.1);
            margin-bottom: 20px;
        }
        
        .header h1 {
            color: #fdcb6e;
            font-size: 2.5em;
            margin-bottom: 10px;
        }
        
        .header .subtitle {
            color: #636e72;
            font-size: 1.1em;
        }
        
        .status-badge {
            display: inline-block;
            padding: 8px 16px;
            border-radius: 20px;
            font-weight: bold;
            margin-top: 10px;
        }
        
        .status-online {
            background: #00b894;
            color: white;
        }
        
        .status-offline {
            background: #d63031;
            color: white;
        }
        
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
            margin-top: 20px;
        }
        
        .metric {
            background: #f8f9fa;
            padding: 20px;
            border-radius: 12px;
            text-align: center;
            transition: transform 0.2s;
        }
        
        .metric:hover {
            transform: translateY(-5px);
            box-shadow: 0 6px 20px rgba(0,0,0,0.1);
        }
        
        .metric-icon {
            font-size: 2em;
            margin-bottom: 10px;
        }
        
        .metric-label {
            color: #636e72;
            font-size: 0.9em;
            margin-bottom: 8px;
        }
        
        .metric-value {
            color: #2d3436;
            font-size: 2em;
            font-weight: bold;
        }
        
        .metric-unit {
            color: #636e72;
            font-size: 0.7em;
        }
        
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
        
        .history-table td {
            padding: 12px;
            border-bottom: 1px solid #dfe6e9;
        }
        
        .history-table tr:hover {
            background: #f8f9fa;
        }
        
        .stable-yes {
            color: #00b894;
            font-weight: bold;
        }
        
        .stable-no {
            color: #d63031;
            font-weight: bold;
        }
        
        .loading {
            text-align: center;
            padding: 40px;
            color: #636e72;
            font-style: italic;
        }
        
        .chart-container {
            margin-top: 20px;
            height: 300px;
            position: relative;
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
            <h1>🐝 BeeHive Monitor</h1>
            <p class="subtitle">Real-time Hive Weight & Climate Monitoring</p>
            <span class="status-badge" id="statusBadge">⚪ Connecting...</span>
        </div>
        
        <div class="card">
            <div class="card-title">📊 Current Reading</div>
            <div id="currentData" class="loading">Waiting for data...</div>
        </div>
        
        <div class="card">
            <div class="card-title">📈 Today's History</div>
            <div id="historyData" class="loading">Loading history...</div>
        </div>
    </div>
    
    <script>
        let latestData = null;
        
        function updateStatus(online) {
            const badge = document.getElementById('statusBadge');
            if (online) {
                badge.className = 'status-badge status-online';
                badge.textContent = '✓ Connected';
            } else {
                badge.className = 'status-badge status-offline';
                badge.textContent = '✗ No Signal';
            }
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
                        <div class="metric-label">Hive Weight</div>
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
                        <div class="metric-icon">💧</div>
                        <div class="metric-label">Humidity (Out)</div>
                        <div class="metric-value">
                            ${data.humidity_outside.toFixed(1)}
                            <span class="metric-unit">%</span>
                        </div>
                    </div>
                    <div class="metric">
                        <div class="metric-icon">${data.stable ? '✓' : '⚠'}</div>
                        <div class="metric-label">Status</div>
                        <div class="metric-value" style="font-size: 1.5em;">
                            ${data.stable ? 'Stable' : 'Measuring'}
                        </div>
                    </div>
                </div>
            `;
            
            document.getElementById('currentData').innerHTML = html;
        }
        
        function updateHistory(history) {
            if (!history || history.length === 0) {
                document.getElementById('historyData').innerHTML = 
                    '<div class="loading">No data logged today</div>';
                return;
            }
            
            let html = `
                <table class="history-table">
                    <thead>
                        <tr>
                            <th>Time</th>
                            <th>Weight (g)</th>
                            <th>Temp (°C)</th>
                            <th>Humidity (%)</th>
                            <th>Status</th>
                        </tr>
                    </thead>
                    <tbody>
            `;
            
            // Show most recent first
            for (let i = history.length - 1; i >= 0; i--) {
                const record = history[i];
                html += `
                    <tr>
                        <td>${record.time}</td>
                        <td>${record.weight.toFixed(1)}</td>
                        <td>${record.temp_in.toFixed(1)} / ${record.temp_out.toFixed(1)}</td>
                        <td>${record.hum_in.toFixed(1)} / ${record.hum_out.toFixed(1)}</td>
                        <td class="${record.stable ? 'stable-yes' : 'stable-no'}">
                            ${record.stable ? '✓ Stable' : '⚠ Measuring'}
                        </td>
                    </tr>
                `;
            }
            
            html += '</tbody></table>';
            document.getElementById('historyData').innerHTML = html;
        }
        
        async function fetchCurrentData() {
            try {
                const response = await fetch('/api/current');
                const data = await response.json();
                if (data.available) {
                    latestData = data;
                    updateCurrentData(data);
                    updateStatus(true);
                } else {
                    updateStatus(false);
                }
            } catch (error) {
                console.error('Error fetching current data:', error);
                updateStatus(false);
            }
        }
        
        async function fetchHistory() {
            try {
                const response = await fetch('/api/history');
                const history = await response.json();
                updateHistory(history);
            } catch (error) {
                console.error('Error fetching history:', error);
            }
        }
        
        // Initial load
        fetchCurrentData();
        fetchHistory();
        
        // Update current data every 5 seconds
        setInterval(fetchCurrentData, 5000);
        
        // Update history every 30 seconds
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
  doc["stable"] = (latestPacket.weight_stable && latestPacket.dht_stable);
  doc["sequence"] = latestPacket.sequence;
  doc["timestamp"] = latestPacket.timestamp;
  doc["ago"] = (millis() - lastPacketTime) / 1000;
  
  String json;
  serializeJson(doc, json);
  webServer.send(200, "application/json", json);
}

void handleApiHistory() {
  String json = readTodayLog();
  webServer.send(200, "application/json", json);
}

void handleNotFound() {
  // Captive portal redirect
  webServer.sendHeader("Location", "http://192.168.4.1", true);
  webServer.send(302, "text/plain", "");
}

// ============================================================================
// WIFI & SERVER SETUP
// ============================================================================
void setupWiFiAP() {
  Serial.println("\n[WiFi] Setting up Access Point...");
  
  WiFi.mode(WIFI_AP);
  WiFi.softAP(AP_SSID, AP_PASSWORD);
  
  IPAddress IP = WiFi.softAPIP();
  Serial.print("[WiFi] ✓ AP Started: ");
  Serial.println(AP_SSID);
  Serial.print("[WiFi] IP address: ");
  Serial.println(IP);
  Serial.print("[WiFi] Password: ");
  Serial.println(AP_PASSWORD);
  
  // Setup captive portal
  dnsServer.start(DNS_PORT, "*", WiFi.softAPIP());
  Serial.println("[WiFi] ✓ Captive Portal DNS started");
}

void setupWebServer() {
  Serial.println("\n[WEB] Setting up web server...");
  
  webServer.on("/", handleRoot);
  webServer.on("/api/current", handleApiCurrent);
  webServer.on("/api/history", handleApiHistory);
  webServer.onNotFound(handleNotFound);
  
  webServer.begin();
  Serial.println("[WEB] ✓ Web server started on port 80");
  Serial.println("[WEB] Access at: http://192.168.4.1");
}

// ============================================================================
// SPI SETUP
// ============================================================================
void setupSPI() {
  Serial.println("\n[SPI] Initializing SPI Slave...");
  
  spi_bus_config_t buscfg = {
    .mosi_io_num = PIN_MOSI,
    .miso_io_num = PIN_MISO,
    .sclk_io_num = PIN_SCK,
    .quadwp_io_num = -1,
    .quadhd_io_num = -1,
    .max_transfer_sz = sizeof(SensorPacket),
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
  
  Serial.println("[SPI] ✓ SPI Slave initialized");
  Serial.printf("[SPI] MOSI: GPIO%d, MISO: GPIO%d, SCK: GPIO%d, CS: GPIO%d\n",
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
  Serial.println("║       🐝 ESP32 BeeHive Gateway with WiFi Portal            ║");
  Serial.println("╚══════════════════════════════════════════════════════════════╝\n");
  
  // Initialize RTC
  configTime(0, 0, "pool.ntp.org");
  
  // Initialize storage
  initStorage();
  cleanOldLogs();
  
  // Setup WiFi AP and Web Server
  setupWiFiAP();
  setupWebServer();
  
  // Setup SPI
  setupSPI();
  
  Serial.println("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━");
  Serial.println("✓ System ready!");
  Serial.println("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━");
  Serial.println("\nTo connect:");
  Serial.println("1. Connect phone to WiFi: BeeHive-Monitor");
  Serial.println("2. Enter password: beekeeper123");
  Serial.println("3. Web page should open automatically!");
  Serial.println("   (or go to http://192.168.4.1)\n");
}

// ============================================================================
// MAIN LOOP
// ============================================================================
void loop() {
  // Handle DNS requests for captive portal
  dnsServer.processNextRequest();
  
  // Handle web server
  webServer.handleClient();
  
  // Handle SPI reception (non-blocking with timeout)
  spi_slave_transaction_t t;
  memset(&t, 0, sizeof(t));
  t.length = sizeof(SensorPacket) * 8;
  t.tx_buffer = sendbuf;
  t.rx_buffer = recvbuf;
  
  // Non-blocking receive with short timeout
  esp_err_t ret = spi_slave_transmit(VSPI_HOST, &t, 10 / portTICK_PERIOD_MS);
  
  if (ret == ESP_OK) {
    packetsReceived++;
    SensorPacket* pkt = (SensorPacket*)recvbuf;
    
    // Verify packet
    bool crcValid = verifyCRC(pkt);
    bool headerValid = (pkt->header == PKT_SENSOR_DATA);
    
    if (crcValid && headerValid) {
      // Store latest packet
      memcpy(&latestPacket, pkt, sizeof(SensorPacket));
      hasLatestData = true;
      lastPacketTime = millis();
      
      Serial.println("\n[RX] ✓ Packet received!");
      Serial.printf("  Weight: %.1f g | Temp: %.1f°C / %.1f°C | Hum: %.1f%% / %.1f%%\n",
                    pkt->weight, pkt->temp_inside, pkt->temp_outside,
                    pkt->humidity_inside, pkt->humidity_outside);
      
      // Save to flash
      savePacketToFlash(pkt);
      
    } else {
      crcErrors++;
      Serial.printf("[RX] ✗ Invalid packet (CRC: %s, Header: %s)\n",
                    crcValid ? "OK" : "FAIL",
                    headerValid ? "OK" : "FAIL");
    }
    
    memset(recvbuf, 0, sizeof(recvbuf));
  }
  
  // Small delay to prevent watchdog issues
  delay(1);
}