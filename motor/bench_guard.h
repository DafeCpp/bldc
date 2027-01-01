/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef BENCH_GUARD_H_
#define BENCH_GUARD_H_
#include <math.h>
#include "datatypes.h"

// ADC inputs are integers. Centering first keeps sums and squares exact in float.
typedef struct {
	float sum, squares, low, high;
	float min_mean, max_mean, max_var, max_dev;
} bench_channel;

static inline bool bench_block(volatile bench_channel *c, float raw, unsigned n) {
	float x = raw - 2048;
	if ((n & 63U) == 0) {
		c->sum = c->squares = 0;
		c->low = c->high = x;
	}
	c->sum += x;
	c->squares += x * x;
	if (x < c->low) c->low = x;
	if (x > c->high) c->high = x;
	if ((n & 63U) != 63) return true;

	float mean = c->sum / 64;
	float var = c->squares / 64 - mean * mean;
	float dev = mean - c->low;
	if (c->high - mean > dev) dev = c->high - mean;
	if (n == 63 || mean < c->min_mean) c->min_mean = mean;
	if (n == 63 || mean > c->max_mean) c->max_mean = mean;
	if (n == 63 || var > c->max_var) c->max_var = var;
	if (n == 63 || dev > c->max_dev) c->max_dev = dev;
	// Reject stuck channels, excess noise, spikes and cumulative drift.
	return var > 0 && var <= 36 && dev <= 24 && c->max_mean - c->min_mean <= 3;
}

typedef struct {
	bench_channel channel[2];
	unsigned count, peak, samples;
	unsigned idle_fail, bus_fail, range_fail, noise_fail;
	float last_a, last_b, last_bus;
	float a, b;
} bench_zero;

// Sample the two current amplifiers with PWM disabled. Wait for 4096
// consecutive stable inputs, then average 512 fresh V0 samples.
static inline bool bench_zero_step(volatile bench_zero *z, bool idle, float a, float b, float bus) {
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
	} else {
		// Only consecutive qualified samples contribute to the average.
		if (++z->count <= 4096) {
			if (z->count > z->peak) z->peak = z->count;
			return false;
		}
		unsigned n = z->count - 4097;
		bool ok_a = bench_block(&z->channel[0], a, n);
		bool ok_b = bench_block(&z->channel[1], b, n);
		if (ok_a && ok_b) {
			z->a += a;
			z->b += b;
			if (z->count > z->peak) z->peak = z->count;
			return n == 511;
		}
		z->noise_fail++;
	}
	z->count = 0;
	z->a = z->b = 0;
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
