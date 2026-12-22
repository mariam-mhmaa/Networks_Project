#ifndef MCT431_BENCHMARK_SERIAL_FRAMES_H
#define MCT431_BENCHMARK_SERIAL_FRAMES_H

#include "protocol.h"
#include "responder.h"

#define BENCHMARK_SLIP_MAX (2 * BENCHMARK_ATR_MAX_RECORD + 2)

typedef struct {
    slip_decoder_t decoder;
    benchmark_counts counts;
} benchmark_serial_frames;

void benchmark_serial_feed(benchmark_serial_frames *service, const uint8_t *bytes, size_t size,
                           benchmark_emit_fn emit, void *context);

#endif
