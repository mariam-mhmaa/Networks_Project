/* Benchmark ATR policy over the portable station CRC and wire validation. */
#include "atr.h"
#include "../../stations/production/firmware/main/protocol.h"

enum { HEADER_SIZE = 8, CRC_SIZE = 2 };

static bool valid_size(size_t size)
{
    return size == 16 || size == 64 || size == BENCHMARK_ATR_MAX_PAYLOAD;
}

static uint8_t payload_byte(uint32_t seq, size_t offset)
{
    return (uint8_t)((seq + (uint32_t)offset) % 256u);
}

bool benchmark_atr_payload(uint32_t seq, uint8_t *output, size_t size)
{
    if (!output || !valid_size(size)) return false;
    for (size_t i = 0; i < size; ++i) output[i] = payload_byte(seq, i);
    return true;
}

size_t benchmark_atr_encode(uint16_t test_id, uint32_t seq, size_t payload_size,
                            uint8_t *output, size_t capacity)
{
    if (!output || !test_id || !valid_size(payload_size) ||
        capacity < HEADER_SIZE + payload_size + CRC_SIZE) return 0;

    output[0] = (uint8_t)(test_id >> 8);
    output[1] = (uint8_t)test_id;
    for (unsigned i = 0; i < 4; ++i) output[2 + i] = (uint8_t)(seq >> (24 - 8 * i));
    output[6] = (uint8_t)(payload_size >> 8);
    output[7] = (uint8_t)payload_size;
    (void)benchmark_atr_payload(seq, output + HEADER_SIZE, payload_size);

    size_t body_length = HEADER_SIZE + payload_size;
    uint16_t crc = atr_crc16(output, body_length);
    output[body_length] = (uint8_t)(crc >> 8);
    output[body_length + 1] = (uint8_t)crc;
    return body_length + CRC_SIZE;
}

bool benchmark_atr_decode(const uint8_t *record, size_t length, benchmark_atr_view *view)
{
    if (!record || !view || length > BENCHMARK_ATR_MAX_RECORD ||
        !atr_validate(record, length)) return false;

    benchmark_atr_view decoded = {
        .test_id = (uint16_t)((uint16_t)record[0] << 8 | record[1]),
        .seq = (uint32_t)record[2] << 24 | (uint32_t)record[3] << 16 |
               (uint32_t)record[4] << 8 | record[5],
        .payload_length = length - HEADER_SIZE - CRC_SIZE,
        .payload = record + HEADER_SIZE,
    };
    if (!decoded.test_id || !valid_size(decoded.payload_length)) return false;
    for (size_t i = 0; i < decoded.payload_length; ++i) {
        if (decoded.payload[i] != payload_byte(decoded.seq, i)) return false;
    }
    *view = decoded;
    return true;
}

const uint8_t *benchmark_atr_echo(const uint8_t *record, size_t length)
{
    benchmark_atr_view view;
    return benchmark_atr_decode(record, length, &view) ? record : NULL;
}
