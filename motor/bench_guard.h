/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef BENCH_GUARD_H_
#define BENCH_GUARD_H_
#include <math.h>
#include "datatypes.h"

// 10 kHz system clock, 12.5 kHz ADC callbacks on the fixed HW410 profile.
enum { ZERO_BEGIN = 20000, ZERO_END = 30000, ZERO_N = 12500, ZERO_BLOCK = 125 };
_Static_assert(ZERO_N % ZERO_BLOCK == 0, "partial zero block");

// ADC inputs are integers. Centering first keeps sums and squares exact in float.
typedef struct {
	float sum, squares, low, high;
	float min_mean, max_mean, max_var, max_dev;
} bench_channel;

static inline bool bench_block(volatile bench_channel *c, float raw, unsigned n) {
	float x = raw - 2048;
	if ((n % ZERO_BLOCK) == 0) {
		c->sum = c->squares = 0;
		c->low = c->high = x;
	}
	c->sum += x;
	c->squares += x * x;
	if (x < c->low) c->low = x;
	if (x > c->high) c->high = x;
	if ((n % ZERO_BLOCK) != ZERO_BLOCK-1) return true;

	float mean = c->sum / ZERO_BLOCK;
	float var = c->squares / ZERO_BLOCK - mean * mean;
	float dev = mean - c->low;
	if (c->high - mean > dev) dev = c->high - mean;
	if (n == ZERO_BLOCK-1 || mean < c->min_mean) c->min_mean = mean;
	if (n == ZERO_BLOCK-1 || mean > c->max_mean) c->max_mean = mean;
	if (n == ZERO_BLOCK-1 || var > c->max_var) c->max_var = var;
	if (n == ZERO_BLOCK-1 || dev > c->max_dev) c->max_dev = dev;
	// Reject stuck channels, excess noise, spikes and cumulative drift.
	return var > 0 && var <= 36 && dev <= 24 && c->max_mean - c->min_mean <= 3;
}

typedef struct {
	bench_channel channel[2];
	unsigned count, peak, samples;
	unsigned idle_fail, bus_fail, range_fail, noise_fail;
	float last_a, last_b, last_bus;
	uint32_t a, b;
	unsigned settled;
	bool failed;
} bench_zero;

// Keep the full integer sum for USB. Subtract the midpoint before converting
// to float because a 12500-sample raw total exceeds 24 significant bits.
static inline float bench_offset(uint32_t sum) {
	return 2048.0f + ((int32_t)sum - 2048 * ZERO_N) / (float)ZERO_N;
}

// Measure only [2,3) seconds from the first initialized ADC callback. An
// invalid window stays inhibited until reboot, never silently moving later.
static inline bool bench_zero_step(volatile bench_zero *z, uint32_t ticks,
		bool idle, float a, float b, float bus) {
	if (z->failed) return false;
	if (ticks >= ZERO_END) {
		z->failed = ticks != ZERO_END || z->count != ZERO_N || !idle ||
				!(bus >= 10.5f && bus <= 12.6f);
		return !z->failed;
	}
	z->samples++;
	z->last_a = a;
	z->last_b = b;
	z->last_bus = bus;
	if (!idle) {
		z->idle_fail++;
	} else if (!(bus >= 10.5f && bus <= 12.6f)) {
		z->bus_fail++;
	} else if (!(fabsf(a - 2048) <= 64 && fabsf(b - 2048) <= 64)) {
		z->range_fail++;
	} else if (ticks < ZERO_BEGIN) {
		z->settled++;
		return false;
	} else if (z->settled >= 4096 && z->count < ZERO_N) {
		bool ok_a = bench_block(&z->channel[0], a, z->count);
		bool ok_b = bench_block(&z->channel[1], b, z->count);
		if (ok_a && ok_b) {
			z->a += (uint32_t)a;
			z->b += (uint32_t)b;
			z->peak = ++z->count;
			return false;
		}
		z->noise_fail++;
	}
	z->settled = 0;
	z->failed = ticks >= ZERO_BEGIN;
	return false;
}

static inline bool bench_limits(const mc_configuration *c) {
	return c->l_current_max == 5 && c->l_current_min == -5 &&
			c->l_current_max_scale == 1 && c->l_current_min_scale == 1 &&
			c->l_abs_current_max == 5 && c->l_in_current_max == 5 && c->l_in_current_min == 0 &&
			c->lo_in_current_min == 0 && c->lo_current_min >= -5 &&
			c->l_min_erpm == -5000 && c->l_max_erpm == 5000 &&
			c->l_battery_cut_start == 10.5f && c->l_battery_cut_end == 9.9f &&
			c->si_battery_cells == 3 && c->si_motor_poles == 4;
}
#endif
