/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef BENCH_GUARD_H_
#define BENCH_GUARD_H_
#include <math.h>
#include "datatypes.h"

typedef struct {
	unsigned count;
	float a, b;
} bench_zero;

// Sample the two current amplifiers with PWM disabled. Wait for 4096
// consecutive stable inputs, then average 512 fresh V0 samples.
static inline bool bench_zero_step(bench_zero *z, bool idle, float a, float b, float bus) {
	if (!idle || !(bus >= 10.5f && bus <= 12.6f) ||
			!(fabsf(a - 2048) <= 64 && fabsf(b - 2048) <= 64)) {
		*z = (bench_zero){0};
		return false;
	}
	if (++z->count <= 4096) return false;
	unsigned n = z->count - 4097;
	if (n && (fabsf(a - z->a / n) > 8 || fabsf(b - z->b / n) > 8)) {
		*z = (bench_zero){0};
		return false;
	}
	z->a += a;
	z->b += b;
	return n == 511;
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
