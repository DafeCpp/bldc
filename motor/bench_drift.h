/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef BENCH_DRIFT_H_
#define BENCH_DRIFT_H_
#include <stdbool.h>
#include <stdint.h>

// 0..1 s at 50 ms, 1..5 s at 250 ms, 5..60 s at 1 s. Time in 100 us.
enum { DRIFT_WINDOWS = 91 };
typedef struct {
	uint32_t n, rejected, sum_a, sum_b, square_a, square_b, mv, usb;
} drift_window;

typedef struct {
	uint32_t start, end, calibrated;
	unsigned complete;
	drift_window win[DRIFT_WINDOWS];
} bench_drift;

static inline void drift_step(volatile bench_drift *d, uint32_t now, bool idle,
		float a, float b, float bus, bool done, bool usb) {
	if (d->complete >= DRIFT_WINDOWS) return;
	if (!d->end) {
		d->start = now;
		d->end = 500;
	}
	uint32_t t = now - d->start;
	if (done && !d->calibrated) d->calibrated = t;
	if (t >= d->end) {
		if (++d->complete >= DRIFT_WINDOWS) return;
		d->end += d->complete < 20 ? 500 : d->complete < 36 ? 2500 : 10000;
	}
	volatile drift_window *w = &d->win[d->complete];
	if (!(idle && t < d->end && bus >= 10.5f && bus <= 12.6f &&
			a >= 1984 && a <= 2112 && b >= 1984 && b <= 2112)) {
		w->rejected++;
		return;
	}
	int x = (int)a - 2048, y = (int)b - 2048;
	w->n++;
	w->sum_a += (uint32_t)a;
	w->sum_b += (uint32_t)b;
	w->square_a += x*x;
	w->square_b += y*y;
	w->mv += (uint32_t)(bus * 1000);
	w->usb += usb;
}
#endif
