/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef BENCH_SPIKES_H_
#define BENCH_SPIKES_H_
#include "bench_guard.h"

enum { SPIKE_CAP = 256 };
typedef struct {
	uint16_t a, b;
	uint32_t time;
} spike_pair;

typedef struct {
	uint32_t index, time, a, b, sum_a, sum_b;
} spike_event;

typedef struct {
	spike_pair ring[ZERO_BLOCK];
	spike_event events[SPIKE_CAP];
	uint32_t pos, samples, hits, rejected, first, last, min_dt, max_dt;
	uint32_t sum_a, sum_b, prev_a, prev_b;
	bool complete;
} spike_log;

// One callback processes one pair from the preceding block before reuse.
// Flush the final block after 3 s. Never feed these results back to FOC.
static inline void spike_step(volatile spike_log *s, uint32_t t, uint32_t stamp,
		bool idle, uint16_t a, uint16_t b) {
	if (s->complete || t < ZERO_BEGIN) return;
	unsigned n = s->pos, slot = n % ZERO_BLOCK;
	if (t < ZERO_END) {
		s->samples++;
		if (!idle) s->rejected++;
		if (n >= ZERO_N) return;
	} else if (n < ZERO_N) {
		s->complete = true; // Host rejects missing pairs.
		return;
	}
	if (!slot) {
		s->prev_a = s->sum_a;
		s->prev_b = s->sum_b;
		s->sum_a = s->sum_b = 0;
	}
	if (n >= ZERO_BLOCK) {
		spike_pair p = s->ring[slot];
		int da = p.a * ZERO_BLOCK - (int)s->prev_a;
		int db = p.b * ZERO_BLOCK - (int)s->prev_b;
		if (da > 24*ZERO_BLOCK || da < -24*ZERO_BLOCK ||
				db > 24*ZERO_BLOCK || db < -24*ZERO_BLOCK) {
			unsigned i = s->hits++;
			if (i < SPIKE_CAP) {
				s->events[i] = (spike_event){n-ZERO_BLOCK, p.time, p.a, p.b, s->prev_a, s->prev_b};
			}
		}
	}
	if (n < ZERO_N) {
		if (!n) s->first = stamp;
		else {
			uint32_t dt = stamp - s->last;
			if (n == 1 || dt < s->min_dt) s->min_dt = dt;
			if (dt > s->max_dt) s->max_dt = dt;
		}
		s->last = stamp;
		s->ring[slot] = (spike_pair){a,b,stamp-s->first};
		s->sum_a += a;
		s->sum_b += b;
	}
	if (++s->pos == ZERO_N + ZERO_BLOCK) s->complete = true;
}
#endif
