#include <SPI.h>
#include <SD.h>

#define CS_PIN   PA4
#define MOSI_PIN PB5
#define MISO_PIN PB4
#define SCK_PIN  PB3

File f;

void setup() {
  Serial.begin(115200);
  delay(800);

  // Map SPI to PB3/4/5
  pinMode(CS_PIN, OUTPUT);
  digitalWrite(CS_PIN, HIGH);
  SPI.setSCLK(SCK_PIN);
  SPI.setMISO(MISO_PIN);
  SPI.setMOSI(MOSI_PIN);
  SPI.begin();

  Serial.println("\nSTM32WL55 SD over SPI");

  if (!SD.begin(CS_PIN)) {
    Serial.println("SD init FAILED.");
    while (1);
  }
  Serial.println("SD init OK!");

  // 1) List root
  Serial.println("\n[Root dir]");
  File root = SD.open("/");
  for (;;) {
    File e = root.openNextFile();
    if (!e) break;
    Serial.print("  ");
    Serial.print(e.name());
    Serial.print("  ");
    Serial.print(e.size());
    Serial.println(" B");
    e.close();
  }

  // 2) Append one line to log.csv (created if missing)
  f = SD.open("/log.csv", FILE_WRITE);
  if (!f) { Serial.println("Open log.csv failed"); while (1); }
  if (f.size() == 0) f.println("ms,value");  // header on first create
  f.print(millis()); f.print(','); f.println(42);  // demo data
  f.flush(); f.close();
  Serial.println("\nWrote one line to /log.csv");

  // 3) Read it back
  f = SD.open("/log.csv", FILE_READ);
  Serial.println("\n[log.csv]");
  while (f.available()) Serial.write(f.read());
  f.close();

  // 4) Quick write speed sniff (not a benchmark, just sanity)
  const size_t N = 1024UL * 10; // 10 KB
  uint8_t buf[128]; memset(buf, 0xA5, sizeof(buf));
  unsigned long t0 = millis();
  f = SD.open("/speed.bin", FILE_WRITE);
  for (size_t i = 0; i < N; i += sizeof(buf)) f.write(buf, sizeof(buf));
  f.close();
  unsigned long dt = millis() - t0;
  float kbps = (N / 1024.0f) / (dt / 1000.0f);
  Serial.print("\nWrote 10 KB in "); Serial.print(dt); Serial.print(" ms → ~");
  Serial.print(kbps); Serial.println(" KB/s");
}

void loop() {}
