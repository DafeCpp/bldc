/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef HFI_DIAGNOSTIC_H_
#define HFI_DIAGNOSTIC_H_

#include <math.h>
#include <stdbool.h>
#include <stdint.h>

// HW410, 25 kHz switching, one control step per V0 (12.5 kHz).
// Each pair consists of two consecutive steps with opposite injection.
enum { HFI_DIAG_SETTLE = 8, HFI_DIAG_WINDOW = 16, HFI_DIAG_SKIP = 2,
       HFI_DIAG_PAIRS = HFI_DIAG_SETTLE + 2 * HFI_DIAG_WINDOW,
       HFI_DIAG_MAX_STEPS = 125, HFI_DIAG_MAX_US = 10000 };

typedef enum {
	HFI_DIAG_IDLE, HFI_DIAG_RUNNING, HFI_DIAG_OK, HFI_DIAG_ABORT,
	HFI_DIAG_TIMEOUT, HFI_DIAG_OVERCURRENT, HFI_DIAG_INVALID, HFI_DIAG_FAULT
} hfi_diag_status;

typedef struct {
	uint32_t sequence;
	hfi_diag_status status;
	unsigned steps, pairs;
	float voltage, current, peak, positive, reference, diff;
	float before, after;
	bool flip;
	uint32_t elapsed_us;
} hfi_diag_result;

static inline bool hfi_diag_request_valid(const volatile hfi_diag_result *d,
		uint32_t sequence, float voltage, float current) {
	return d->status != HFI_DIAG_RUNNING && sequence != 0 && sequence == d->sequence + 1 &&
			voltage >= 0.1f && voltage <= 0.4f && current >= 0.1f && current <= 0.5f;
}

static inline float hfi_diag_id(const volatile hfi_diag_result *d) {
	return d->pairs >= HFI_DIAG_SETTLE && d->pairs < HFI_DIAG_SETTLE + HFI_DIAG_WINDOW ?
			d->current : 0.0f;
}

static inline hfi_diag_status hfi_diag_guard(volatile hfi_diag_result *d,
		float a, float b, float c, uint32_t us) {
	if (us >= HFI_DIAG_MAX_US || d->steps >= HFI_DIAG_MAX_STEPS) {
		return HFI_DIAG_TIMEOUT;
	}
	if (!isfinite(a) || !isfinite(b) || !isfinite(c)) {
		return HFI_DIAG_INVALID;
	}
	d->peak = fmaxf(d->peak, fmaxf(fabsf(a), fmaxf(fabsf(b), fabsf(c))));
	if (d->peak >= 5.0f) {
		return HFI_DIAG_OVERCURRENT;
	}
	d->steps++;
	return HFI_DIAG_RUNNING;
}

// Same sign convention and percentage offset as D-axis Single Pulse.
// Discard transition pairs, including the delayed V7 modulation.
static inline hfi_diag_status hfi_diag_sample(volatile hfi_diag_result *d,
		float di, float angle, unsigned threshold) {
	if (!isfinite(di) || !isfinite(angle) || d->pairs >= HFI_DIAG_PAIRS) {
		return HFI_DIAG_INVALID;
	}
	unsigned n = d->pairs++;
	if (n >= HFI_DIAG_SETTLE) {
		n -= HFI_DIAG_SETTLE;
		if (n % HFI_DIAG_WINDOW >= HFI_DIAG_SKIP) {
			if (n < HFI_DIAG_WINDOW) {
				d->positive += di;
			} else {
				d->reference += di;
			}
		}
	}
	if (d->pairs != HFI_DIAG_PAIRS) {
		return HFI_DIAG_RUNNING;
	}
	d->positive /= HFI_DIAG_WINDOW - HFI_DIAG_SKIP;
	d->reference /= HFI_DIAG_WINDOW - HFI_DIAG_SKIP;
	if (!isfinite(d->positive) || !isfinite(d->reference) ||
			fabsf(d->reference) < 0.01f || d->positive * d->reference <= 0.0f) {
		return HFI_DIAG_INVALID;
	}
	d->diff = (d->reference - d->positive) / d->reference;
	if (!isfinite(d->diff)) {
		return HFI_DIAG_INVALID;
	}
	d->flip = d->diff + (float)threshold / 100.0f > 0.0f;
	d->before = angle;
	d->after = d->flip ? angle + 3.14159265359f : angle;
	if (d->after > 3.14159265359f) {
		d->after -= 6.28318530718f;
	}
	return HFI_DIAG_OK;
}
#endif
