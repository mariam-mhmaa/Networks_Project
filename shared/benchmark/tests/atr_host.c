/* Reads the shared CSV on stdin and writes the C-encoded record hex for each row. */
#include "../atr.h"
#include "../../../stations/production/firmware/main/protocol.h"

#include <inttypes.h>
#include <stdio.h>
#include <string.h>

#define CHECK(condition) do {                                      \
    if (!(condition)) {                                            \
        fprintf(stderr, "Line %d failed: %s\n", __LINE__, #condition); \
        return false;                                              \
    }                                                              \
} while (0)

static void update_crc(uint8_t *record, size_t length)
{
    uint16_t crc = atr_crc16(record, length - 2);
    record[length - 2] = (uint8_t)(crc >> 8);
    record[length - 1] = (uint8_t)crc;
}

static bool rejects(const uint8_t *record, size_t length)
{
    benchmark_atr_view view = { .test_id = 42 };
    return !benchmark_atr_decode(record, length, &view) && view.test_id == 42 &&
           !benchmark_atr_echo(record, length);
}

static bool check_invalid_records(const uint8_t *record, size_t length)
{
    uint8_t changed[BENCHMARK_ATR_MAX_RECORD + 1];
    memcpy(changed, record, length);
    changed[length] = 0;
    CHECK(rejects(changed, 7));
    CHECK(rejects(changed, length - 1));
    CHECK(rejects(changed, length + 1));
    changed[length - 1] ^= 1;
    CHECK(rejects(changed, length));

    memcpy(changed, record, length);
    changed[7] ^= 1;
    update_crc(changed, length);
    CHECK(rejects(changed, length));
    update_crc(changed, length + 1);
    CHECK(atr_validate(changed, length + 1));
    CHECK(rejects(changed, length + 1)); /* Structurally valid, unsupported size. */

    memcpy(changed, record, length);
    changed[8] ^= 1;
    update_crc(changed, length);
    CHECK(atr_validate(changed, length));
    CHECK(rejects(changed, length));

    memcpy(changed, record, length);
    changed[0] = changed[1] = 0;
    update_crc(changed, length);
    CHECK(rejects(changed, length));
    return true;
}

static bool check_vector(unsigned test_id, uint32_t seq, unsigned size, const char *hex)
{
    uint8_t record[BENCHMARK_ATR_MAX_RECORD];
    char encoded[2 * BENCHMARK_ATR_MAX_RECORD + 1];
    benchmark_atr_view view;
    CHECK(size <= BENCHMARK_ATR_MAX_PAYLOAD && test_id <= UINT16_MAX);
    CHECK(!benchmark_atr_encode(0, seq, size, record, sizeof(record)));
    CHECK(!benchmark_atr_encode((uint16_t)test_id, seq, 17, record, sizeof(record)));
    CHECK(!benchmark_atr_encode((uint16_t)test_id, seq, size, record, size + 9u));
    size_t length = benchmark_atr_encode((uint16_t)test_id, seq, size, record, sizeof(record));
    CHECK(length == size + 10u);
    for (size_t i = 0; i < length; ++i) {
        (void)snprintf(encoded + 2 * i, 3, "%02x", (unsigned)record[i]);
    }
    CHECK(strcmp(encoded, hex) == 0);
    CHECK(benchmark_atr_decode(record, length, &view));
    CHECK(view.test_id == test_id && view.seq == seq && view.payload_length == size);
    CHECK(view.payload == record + 8);
    CHECK(benchmark_atr_echo(record, length) == record);
    CHECK(check_invalid_records(record, length));
    puts(encoded);
    return true;
}

int main(void)
{
    char line[320];
    if (atr_crc16((const uint8_t *)"123456789", 9) != 0x29b1 || !protocol_self_test()) return 1;
    if (!fgets(line, sizeof(line), stdin)) return 1;
    unsigned rows = 0;
    while (fgets(line, sizeof(line), stdin)) {
        unsigned test_id, size;
        uint32_t seq;
        char hex[2 * BENCHMARK_ATR_MAX_RECORD + 1];
        if (sscanf(line, "%u,%" SCNu32 ",%u,%276s", &test_id, &seq, &size, hex) != 4 ||
            !check_vector(test_id, seq, size, hex)) return 1;
        ++rows;
    }
    return rows == 0 || ferror(stdin);
}
