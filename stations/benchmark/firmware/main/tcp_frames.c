#include "tcp_frames.h"

#include <string.h>

typedef struct {
    benchmark_emit_fn send;
    void *context;
} tcp_output;

static bool send_frame(const uint8_t *record, size_t length, void *context)
{
    tcp_output *output = context;
    /* A valid ATR fits in one length byte. The prefix still occupies four bytes. */
    uint8_t wire[4 + BENCHMARK_ATR_MAX_RECORD] = {0, 0, 0, (uint8_t)length};
    memcpy(wire + 4, record, length);
    return output->send(wire, length + 4, output->context);
}

bool benchmark_tcp_feed(benchmark_tcp_frames *reader, benchmark_counts *counts,
                        const uint8_t *bytes, size_t size, benchmark_emit_fn emit, void *context)
{
    tcp_output output = {emit, context};
    for (size_t i = 0; i < size; ++i) {
        if (reader->prefix_used < sizeof(reader->prefix)) {
            reader->prefix[reader->prefix_used++] = bytes[i];
            if (reader->prefix_used != sizeof(reader->prefix)) continue;
            uint32_t length = (uint32_t)reader->prefix[0] << 24 | (uint32_t)reader->prefix[1] << 16 |
                              (uint32_t)reader->prefix[2] << 8 | reader->prefix[3];
            if (length < 26 || length > BENCHMARK_ATR_MAX_RECORD) {
                ++counts->framing_errors;
                return false;
            }
            reader->expected = length;
            continue;
        }
        reader->body[reader->body_used++] = bytes[i];
        if (reader->body_used == reader->expected) {
            if (!benchmark_respond(counts, reader->body, reader->expected, send_frame, &output)) {
                return false;
            }
            reader->prefix_used = reader->body_used = 0;
            ++reader->completed;
        }
    }
    return true;
}
