#ifndef MCT431_BENCHMARK_RESPONDER_H
#define MCT431_BENCHMARK_RESPONDER_H

#include "atr.h"

#ifdef ESP_PLATFORM
#include <stdatomic.h>
typedef _Atomic uint32_t benchmark_counter;
#else
typedef uint32_t benchmark_counter;
#endif

typedef struct {
    benchmark_counter valid_records;
    benchmark_counter invalid_records;
    benchmark_counter framing_errors;
    benchmark_counter tx_errors;
} benchmark_counts;

const benchmark_counts *benchmark_serial_counts(void);
const benchmark_counts *benchmark_tcp_counts(void);
const benchmark_counts *benchmark_udp_counts(void);
const benchmark_counts *benchmark_mqtt_counts(void);
const benchmark_counts *benchmark_modbus_counts(void);

typedef bool (*benchmark_emit_fn)(const uint8_t *bytes, size_t length, void *context);

/* Invalid ATRs are consumed silently. False means the reply could not be sent. */
bool benchmark_respond(benchmark_counts *counts, const uint8_t *record, size_t length,
                       benchmark_emit_fn emit, void *context);

#endif
