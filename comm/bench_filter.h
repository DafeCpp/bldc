/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef BENCH_FILTER_H_
#define BENCH_FILTER_H_

#include <string.h>
#include "datatypes.h"

// Only the literal HFI calls and the tagged reads used by hfi_trace.py.
// No general expressions, callbacks, imports, terminal commands or script uploads.
static inline bool bench_take(const char **p, const char *literal) {
	size_t n = strlen(literal);
	if (strncmp(*p, literal, n)) return false;
	*p += n;
	return true;
}

static inline bool bench_number(const char **p, bool decimal) {
	const char *start = *p;
	while (**p >= '0' && **p <= '9') (*p)++;
	if (*p == start || *p - start > 10) return false;
	if (decimal && bench_take(p, ".")) {
		start = *p;
		while (**p >= '0' && **p <= '9') (*p)++;
		return *p > start && *p - start <= 6;
	}
	if (!decimal) bench_take(p, "u32");
	return true;
}

static inline bool bench_read(const char **p) {
	if (bench_take(p, "(hfi-trace-info)") || bench_take(p, "(hfi-measure-result)") ||
			bench_take(p, "(get-hfi-res)")) return true;
	return (bench_take(p, "(hfi-trace-row ") || bench_take(p, "(hfi-trace-tim1 ")) &&
			bench_number(p, false) && bench_take(p, " ") && bench_number(p, false) &&
			bench_take(p, ")");
}

static inline bool bench_repl(const unsigned char *data, unsigned len) {
	if (!len || len > 255 || data[len - 1] || memchr(data, 0, len - 1)) return false;
	const char *p = (const char*)data;
	if (bench_take(&p, "(hfi-measure ")) {
		return bench_number(&p, false) && bench_take(&p, " ") && bench_number(&p, true) &&
				bench_take(&p, " ") && bench_number(&p, true) && !strcmp(p, ")");
	}
	if (bench_take(&p, "(print")) {
		unsigned count = 0;
		while (bench_take(&p, " (cons ")) {
			if (++count > 4 || !bench_number(&p, false) || !bench_take(&p, " ") ||
					!bench_read(&p) || !bench_take(&p, ")")) return false;
		}
		return count && !strcmp(p, ")");
	}
	return bench_read(&p) && !*p;
}

static inline bool bench_packet(COMM_PACKET_ID cmd, const unsigned char *data, unsigned len) {
	switch (cmd) {
	case COMM_FW_VERSION:
	case COMM_FW_INFO:
	case COMM_GET_VALUES:
	case COMM_GET_VALUES_SETUP:
	case COMM_GET_MCCONF:
	case COMM_GET_MCCONF_DEFAULT:
	case COMM_GET_APPCONF:
	case COMM_GET_APPCONF_DEFAULT:
	case COMM_ALIVE:
		return len == 0;
	case COMM_GET_VALUES_SELECTIVE:
	case COMM_GET_VALUES_SETUP_SELECTIVE:
		return len == 4;
	case COMM_LISP_REPL_CMD:
		return bench_repl(data, len);
	default:
		return false;
	}
}

// VESC Tool Heatshrink images use ordinary write packets. Sectors 8..10
// are the staging area. Never allow a write into the bootloader at sector 11.
static inline bool bench_update(COMM_PACKET_ID cmd, const unsigned char *data, unsigned len) {
	if (cmd == COMM_JUMP_TO_BOOTLOADER) return len == 0;
	if (len < 4) return false;
	uint32_t value = ((uint32_t)data[0] << 24) | ((uint32_t)data[1] << 16) |
			((uint32_t)data[2] << 8) | data[3];
	switch (cmd) {
	case COMM_ERASE_NEW_APP: return len == 4 && value > 0 && value <= 524280;
	case COMM_WRITE_NEW_APP_DATA: return len > 4 && len <= 388 && value <= 393216 - (len - 4);
	default: return false;
	}
}
#endif
