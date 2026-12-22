#ifndef MCT431_BENCHMARK_ATR_H
#define MCT431_BENCHMARK_ATR_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define BENCHMARK_ATR_MAX_PAYLOAD 128
#define BENCHMARK_ATR_MAX_RECORD (8 + BENCHMARK_ATR_MAX_PAYLOAD + 2)

typedef struct {
    uint16_t test_id;
    uint32_t seq;
    size_t payload_length;
    const uint8_t *payload; /* Borrows bytes from the input record. */
} benchmark_atr_view;

bool benchmark_atr_payload(uint32_t seq, uint8_t *output, size_t size);

/* Returns the record length, or zero on invalid arguments or short capacity. */
size_t benchmark_atr_encode(uint16_t test_id, uint32_t seq, size_t payload_size,
                            uint8_t *output, size_t capacity);

/* Leaves the view untouched on rejection. */
bool benchmark_atr_decode(const uint8_t *record, size_t length, benchmark_atr_view *view);

/* Returns the input pointer with the original length on success, or NULL. */
const uint8_t *benchmark_atr_echo(const uint8_t *record, size_t length);

#endif
