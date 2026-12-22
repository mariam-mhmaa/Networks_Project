#include "serial_frames.h"

typedef struct {
    benchmark_emit_fn send;
    void *context;
} serial_output;

static bool send_slip(const uint8_t *record, size_t length, void *context)
{
    serial_output *output = context;
    uint8_t wire[BENCHMARK_SLIP_MAX];
    size_t size = slip_encode(record, length, wire, sizeof(wire));
    return size && output->send(wire, size, output->context);
}

void benchmark_serial_feed(benchmark_serial_frames *service, const uint8_t *bytes, size_t size,
                           benchmark_emit_fn emit, void *context)
{
    serial_output output = {emit, context};
    for (size_t i = 0; i < size; ++i) {
        size_t length = 0;
        int status = slip_feed(&service->decoder, bytes[i], &length);
        if (status < 0) ++service->counts.framing_errors;
        if (status > 0) {
            benchmark_respond(&service->counts, service->decoder.data, length, send_slip, &output);
        }
    }
}
