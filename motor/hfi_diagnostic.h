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

// All times relative to request, in microseconds. -1 denotes a missing event.
typedef struct {
	uint32_t us;
	float ia, ib, ic, id, iq, id_ref, iq_ref, angle, injection;
	int32_t write_us;
	uint16_t ccr1, ccr2, ccr3;
	uint8_t pwm, controlled;
} hfi_trace_row;

typedef struct {
	uint32_t us;
	uint16_t ccmr1, ccmr2, ccer, bdtr, cr1, cr2, arr, psc;
	unsigned errors;
} hfi_tim1;

typedef struct {
	uint32_t sequence;
	unsigned count, written, snapshots, errors;
	int32_t start, first, pulse_on, pulse_off, last, stop, verified;
	bool pending;
} hfi_trace_info;

// STM32F405 RM0090 TIM1. Only examine channels 1..3. HW410 uses
// active-high outputs, forced inactive on shutdown, PWM1 while driving.
// CCPC means readback alone cannot establish the state at the MOSFETs.
static inline unsigned hfi_tim1_errors(const hfi_tim1 *r, bool on, unsigned top) {
	unsigned mode = on ? 0x60 : 0x40;
	unsigned e = 0;
	if ((r->ccmr1 & 0x7373) != mode * 0x101 || (r->ccmr2 & 0x73) != mode) e |= 1;
	if ((r->ccer & 0x0fff) != (on ? 0x555 : 0x111)) e |= 2;
	// MOE remains set in normal stop. AOE, break enable and locks are off.
	if ((r->bdtr & 0xd300) != 0x8000) e |= 4;
	if ((r->cr1 & 0x006b) != 0x21 || !(r->cr2 & 1)) e |= 8;
	if (r->arr != top || r->psc != 0) e |= 16;
	return e;
}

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
