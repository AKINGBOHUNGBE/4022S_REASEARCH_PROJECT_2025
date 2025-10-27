#pragma once

// ==========================================================================
//  LOAD CELL CALIBRATION PARAMETERS
//  Generated: 2025-10-06 19:44:21
// ==========================================================================

// 2-POINT CALIBRATION
const float CALIB_SLOPE_2PT  = 0.03920244;  // g per ADC count
const float CALIB_OFFSET_2PT = 127731.96;      // ADC at 0g

// 3-POINT CALIBRATION
const float CALIB_SLOPE_3PT  = 0.03919674;  // g per ADC count
const float CALIB_OFFSET_3PT = 128726.51;      // ADC at 0g

// RECOMMENDED: Use 2-POINT calibration
// Expected accuracy: ±1.2g typical

float read_weight_2pt(long raw_adc) {
    return CALIB_SLOPE_2PT * (raw_adc - CALIB_OFFSET_2PT);
}

float read_weight_3pt(long raw_adc) {
    return CALIB_SLOPE_3PT * (raw_adc - CALIB_OFFSET_3PT);
}
