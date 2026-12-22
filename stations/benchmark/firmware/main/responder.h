#ifndef MCT431_BENCHMARK_RESPONDER_H
#define MCT431_BENCHMARK_RESPONDER_H

#include "atr.h"

typedef struct {
    uint32_t valid_records;
    uint32_t invalid_records;
    uint32_t framing_errors;
    uint32_t tx_errors;
} benchmark_counts;

typedef bool (*benchmark_emit_fn)(const uint8_t *bytes, size_t length, void *context);

/* Invalid ATRs are consumed silently. False means the reply could not be sent. */
bool benchmark_respond(benchmark_counts *counts, const uint8_t *record, size_t length,
                       benchmark_emit_fn emit, void *context);

#endif
