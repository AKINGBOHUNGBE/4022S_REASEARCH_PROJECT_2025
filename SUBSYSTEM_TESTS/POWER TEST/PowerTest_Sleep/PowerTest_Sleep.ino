/*
 * ============================================================================
 *  POWER SUBSYSTEM TEST - SLEEP MODE
 *  Measures power consumption during deep sleep (STOP2 mode)
 *  No sensors, no SD, no LoRa - just sleep/wake cycles
 *  2-minute sleep cycles for faster testing
 * ============================================================================
 */

#include <STM32LowPower.h>
#include <STM32RTC.h>

// ============================================================================
// SLEEP TEST CONFIGURATION
// ============================================================================
#define TEST_PHASE          "SLEEP_POWER_TEST"
#define SLEEP_DURATION      120     // 2 minutes
#define MAX_CYCLES          30      // 1 hour total test

// ============================================================================
// GLOBAL OBJECTS
// ============================================================================
STM32RTC& rtc = STM32RTC::getInstance();

// ============================================================================
// GLOBAL STATE
// ============================================================================
uint32_t cycle_count = 0;

// ============================================================================
// RTC CALLBACK
// ============================================================================
void rtc_alarm_callback(void* data) {
  (void)data;
  // Just wake up, do nothing
}

// ============================================================================
// RTC SETUP
// ============================================================================
void setup_rtc() {
  rtc.begin();
  rtc.setEpoch(0);
  Serial.println("[RTC] ✓ Initialized");
}

// ============================================================================
// SLEEP FUNCTION
// ============================================================================
void enter_deep_sleep() {
  Serial.print("\n[SLEEP] Cycle ");
  Serial.print(cycle_count);
  Serial.print(" - Entering STOP2 deep sleep for 2 minutes...");
  Serial.flush();
  delay(100);
  
  // Configure RTC alarm for wakeup
  LowPower.enableWakeupFrom(&rtc, rtc_alarm_callback);
  rtc.setAlarmEpoch(rtc.getEpoch() + SLEEP_DURATION);
  
  // Enter STOP2 mode (lowest power consumption)
  LowPower.deepSleep();
  
  delay(10);
}

// ============================================================================
// SETUP
// ============================================================================
void setup() {
  // Small delay for serial to stabilize
  delay(100);
  
  Serial.begin(115200);
  delay(1000);
  
  Serial.println("\n╔════════════════════════════════════════════════════════════╗");
  Serial.println("║   💤 POWER SUBSYSTEM TEST - SLEEP MODE                    ║");
  Serial.println("║      Measuring STOP2 deep sleep consumption                ║");
  Serial.println("╚════════════════════════════════════════════════════════════╝");
  
  Serial.println("\n[CONFIG] 30 cycles × 2 min = 1 hour");
  Serial.println("[CONFIG] All subsystems DISABLED:");
  Serial.println("[CONFIG]   - No sensors");
  Serial.println("[CONFIG]   - No SD card");
  Serial.println("[CONFIG]   - No LoRa");
  Serial.println("[CONFIG]   - Only RTC active for wake-up");
  
  Serial.println("\n[MODE] STOP2 deep sleep mode");
  Serial.println("[MODE] Expected current: <1µA (target)");
  
  setup_rtc();
  LowPower.begin();
  
  Serial.println("\n[POWER] CRITICAL: Record starting battery voltage now!");
  Serial.println("[POWER] This test will run for 1 hour (30 cycles)");
  Serial.println("[POWER] Measure battery voltage again at the end");
  
  Serial.println("\n[INFO] The board will appear 'dead' during sleep");
  Serial.println("[INFO] Serial output only appears briefly after each wake");
  Serial.println("[INFO] LED may blink briefly during wake cycles");
  
  Serial.println("\n[READY] Starting in 10 seconds...");
  delay(10000);
  
  cycle_count = 0;
  
  Serial.println("\n[START] Sleep power test begins now!");
  Serial.println("[START] Entering first sleep cycle...\n");
  Serial.flush();
  delay(500);
}

// ============================================================================
// LOOP
// ============================================================================
void loop() {
  cycle_count++;
  
  // Wake up from sleep
  Serial.println("\n[WAKE] Woke up from sleep");
  Serial.print("[WAKE] Cycle ");
  Serial.print(cycle_count);
  Serial.print(" / ");
  Serial.print(MAX_CYCLES);
  Serial.print(" complete");
  
  if (cycle_count >= MAX_CYCLES) {
    Serial.println("\n\n╔════════════════════════════════════════════════════════════╗");
    Serial.println("║          ✓ SLEEP POWER TEST COMPLETE (1 hour)             ║");
    Serial.println("╠════════════════════════════════════════════════════════════╣");
    Serial.println("║                                                            ║");
    Serial.println("║  NEXT STEPS:                                               ║");
    Serial.println("║  1. Record final battery voltage NOW                      ║");
    Serial.println("║  2. Calculate power consumption from voltage drop         ║");
    Serial.println("║  3. Compare with active mode test results                 ║");
    Serial.println("║  4. Analyze sleep current vs spec (<1µA target)          ║");
    Serial.println("║                                                            ║");
    Serial.println("╚════════════════════════════════════════════════════════════╝");
    
    Serial.println("\n[DONE] Test complete - board will stay awake now");
    Serial.flush();
    
    // Stay awake
    while(1) {
      delay(1000);
    }
  }
  
  // Small delay to allow serial output to complete
  delay(500);
  
  // Go back to sleep
  enter_deep_sleep();
}
