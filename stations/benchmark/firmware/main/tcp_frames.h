#ifndef MCT431_BENCHMARK_TCP_FRAMES_H
#define MCT431_BENCHMARK_TCP_FRAMES_H

#include "responder.h"

typedef struct {
    uint8_t prefix[4];
    size_t prefix_used;
    size_t body_used;
    size_t expected;
    uint32_t completed;
    uint8_t body[BENCHMARK_ATR_MAX_RECORD];
} benchmark_tcp_frames;

/* False terminates the stream. A new connection uses a zeroed reader. */
bool benchmark_tcp_feed(benchmark_tcp_frames *reader, benchmark_counts *counts,
                        const uint8_t *bytes, size_t size, benchmark_emit_fn emit, void *context);

#endif
