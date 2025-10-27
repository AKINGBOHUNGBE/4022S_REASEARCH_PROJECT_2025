#pragma once

// ==========================================================================
//  LOAD CELL CALIBRATION PARAMETERS - POLYNOMIAL CALIBRATION
//  Generated: 2025-10-12 03:04:48
// ==========================================================================

// 2-POINT LINEAR CALIBRATION (Baseline)
const float CALIB_SLOPE_2PT  = 0.04011687;
const float CALIB_OFFSET_2PT = 125593.19;

// 3-POINT LINEAR CALIBRATION
const float CALIB_SLOPE_3PT_LINEAR  = 0.04011627;
const float CALIB_OFFSET_3PT_LINEAR = 120881.71;

// 3-POINT POLYNOMIAL CALIBRATION (RECOMMENDED)
const float POLY_A0 = -5504.082622;           // Constant term
const float POLY_A1 = 0.044377;           // Linear coefficient
const float POLY_A2 = -4.3957773161e-09;          // Quadratic coefficient

// Performance metrics:
// - RMSE: 1.17g
// - Mean Error: 0.94g
// - Max Error: 3.25g

// ==================== CALIBRATION FUNCTIONS ====================

// 2-Point Linear (simple, fast)
float read_weight_2pt_linear(long raw_adc) {
    return CALIB_SLOPE_2PT * (raw_adc - CALIB_OFFSET_2PT);
}

// 3-Point Linear
float read_weight_3pt_linear(long raw_adc) {
    return CALIB_SLOPE_3PT_LINEAR * (raw_adc - CALIB_OFFSET_3PT_LINEAR);
}

// 3-Point Polynomial (RECOMMENDED - best accuracy)
float read_weight_3pt_polynomial(long raw_adc) {
    // Formula: weight = a0 + a1*ADC + a2*ADC²
    float adc_float = (float)raw_adc;
    return POLY_A0 + POLY_A1 * adc_float + POLY_A2 * adc_float * adc_float;
}

// ==================== EXAMPLE USAGE ====================

void loop() {
    if (scale.is_ready()) {
        // Get averaged reading for stability
        long raw_adc = scale.read_average(10);
        
        // Use polynomial calibration for best accuracy
        float weight = read_weight_3pt_polynomial(raw_adc);
        
        // Optional: bound check
        if (weight < 0) weight = 0;
        if (weight > 15000) weight = -1;  // Error flag
        
        Serial.print("Weight: ");
        Serial.print(weight, 1);
        Serial.println(" g");
        
        delay(500);
    }
}
