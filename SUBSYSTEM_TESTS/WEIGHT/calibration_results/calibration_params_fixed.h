#pragma once

// ==========================================================================
//  LOAD CELL CALIBRATION PARAMETERS (FIXED ANALYSIS)
//  Generated: 2025-10-12 01:48:55
// ==========================================================================

// 2-POINT CALIBRATION
const float CALIB_SLOPE_2PT  = 0.04032357;  // g per ADC count
const float CALIB_OFFSET_2PT = 125803.09;      // ADC at 0g

// 3-POINT CALIBRATION
const float CALIB_SLOPE_3PT  = 0.04032245;  // g per ADC count
const float CALIB_OFFSET_3PT = 121584.31;      // ADC at 0g

// RECOMMENDED: Use 3-POINT calibration
// Expected accuracy: ±226.3g typical

float read_weight_2pt(long raw_adc) {
    return CALIB_SLOPE_2PT * (raw_adc - CALIB_OFFSET_2PT);
}

float read_weight_3pt(long raw_adc) {
    return CALIB_SLOPE_3PT * (raw_adc - CALIB_OFFSET_3PT);
}
