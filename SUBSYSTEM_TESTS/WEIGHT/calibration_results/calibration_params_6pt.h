#pragma once

// ==========================================================================
//  LOAD CELL CALIBRATION PARAMETERS
//  Generated: 2025-10-12 04:51:41
//  Calibration: 6 points
// ==========================================================================

// LINEAR CALIBRATION
const double LINEAR_SLOPE  = 0.03882567;
const double LINEAR_OFFSET = 125704.27;

// POLYNOMIAL CALIBRATION (RECOMMENDED: POLYNOMIAL)
const double POLY_A0 = -4882.853431;
const double POLY_A1 = 0.03883840;
const double POLY_A2 = -1.308614145064e-11;

// Performance metrics:
// - Linear RMSE:     6.05g
// - Polynomial RMSE: 6.02g
// - Improvement:     -0.24g

// ==================== CALIBRATION FUNCTIONS ====================

float adc_to_weight_linear(long raw_adc) {
    return LINEAR_SLOPE * (raw_adc - LINEAR_OFFSET);
}

float adc_to_weight_polynomial(long raw_adc) {
    double adc = (double)raw_adc;
    return POLY_A0 + POLY_A1 * adc + POLY_A2 * adc * adc;
}
