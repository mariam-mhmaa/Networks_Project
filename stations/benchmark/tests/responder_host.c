#include "responder.h"
#include "protocol.h"
#include "serial_frames.h"
#include "tcp_frames.h"
#include "modbus_registers.h"

#include <stdio.h>
#include <string.h>

#define CHECK(test) do { if (!(test)) { fprintf(stderr, "Line %d failed: %s\n", __LINE__, #test); return 1; } } while (0)

typedef struct {
    uint8_t bytes[BENCHMARK_SLIP_MAX];
    size_t length;
    unsigned calls;
    bool fail;
} capture;

static bool collect(const uint8_t *bytes, size_t length, void *context)
{
    capture *out = context;
    if (length > sizeof(out->bytes) || out->fail) return false;
    memcpy(out->bytes, bytes, length);
    out->length = length;
    ++out->calls;
    return true;
}

static int check_serial(const uint8_t *request, size_t length)
{
    uint8_t wire[BENCHMARK_SLIP_MAX * 2];
    size_t size = slip_encode(request, length, wire, BENCHMARK_SLIP_MAX);
    static benchmark_serial_frames service;
    capture out = {0};
    const uint8_t malformed[] = {0xc0, 0xdb, 0, 0xc0};
    benchmark_serial_feed(&service, malformed, sizeof(malformed), collect, &out);
    CHECK(service.counts.framing_errors == 1 && out.calls == 0);
    CHECK(size > length + 2);
    benchmark_serial_feed(&service, wire, 5, collect, &out);
    CHECK(out.calls == 0);
    memcpy(wire + size, wire, size);
    benchmark_serial_feed(&service, wire + 5, 2 * size - 5, collect, &out);
    CHECK(out.calls == 2 && out.length == size && memcmp(out.bytes, wire, size) == 0);
    return 0;
}

static int check_tcp(const uint8_t *request, size_t length)
{
    uint8_t wire[2 * (4 + BENCHMARK_ATR_MAX_RECORD)] = {0, 0, 0, (uint8_t)length};
    size_t size = length + 4;
    memcpy(wire + 4, request, length);
    memcpy(wire + size, wire, size);
    benchmark_tcp_frames reader = {0};
    benchmark_counts counts = {0};
    capture out = {0};
    CHECK(benchmark_tcp_feed(&reader, &counts, wire, 3, collect, &out));
    CHECK(benchmark_tcp_feed(&reader, &counts, wire + 3, 8, collect, &out));
    CHECK(out.calls == 0);
    CHECK(benchmark_tcp_feed(&reader, &counts, wire + 11, 2 * size - 11, collect, &out));
    CHECK(out.calls == 2 && out.length == size && memcmp(out.bytes, wire, size) == 0);
    wire[size - 1] ^= 1;
    CHECK(benchmark_tcp_feed(&reader, &counts, wire, size, collect, &out));
    CHECK(out.calls == 2 && counts.invalid_records == 1);
    wire[0] = 1;
    CHECK(!benchmark_tcp_feed(&reader, &counts, wire, 4, collect, &out));
    CHECK(counts.framing_errors == 1);
    return 0;
}

static int check_modbus(const uint8_t *record, size_t length)
{
    benchmark_modbus state = {0};
    benchmark_counts counts = {0};
    uint8_t stage[146] = {16, 0, 0, 0, 70, 140, 0, (uint8_t)length};
    uint8_t commit[] = {16, 0, 80, 0, 2, 4, 0, 0, 0, 1};
    uint8_t read[] = {3, 0, 96, 0, 75};
    uint8_t reply[152];
    memcpy(stage + 8, record, length);
    CHECK(benchmark_modbus_pdu(&state, &counts, stage, sizeof(stage), reply) == 5);
    CHECK(benchmark_modbus_pdu(&state, &counts, read, sizeof(read), reply) == sizeof(reply));
    CHECK(reply[3] == 0);
    CHECK(benchmark_modbus_pdu(&state, &counts, stage, sizeof(stage) - 1, reply) == 2);
    CHECK(benchmark_modbus_pdu(&state, &counts, commit, sizeof(commit), reply) == 2);
    CHECK(benchmark_modbus_pdu(&state, &counts, stage, sizeof(stage), reply) == 5);
    CHECK(benchmark_modbus_pdu(&state, &counts, commit, sizeof(commit), reply) == 5);
    commit[9] = 2;
    CHECK(benchmark_modbus_pdu(&state, &counts, stage, sizeof(stage), reply) == 5);
    CHECK(benchmark_modbus_pdu(&state, &counts, commit, sizeof(commit), reply) == 2);
    commit[9] = 1;
    CHECK(benchmark_modbus_pdu(&state, &counts, read, sizeof(read), reply) == sizeof(reply));
    CHECK(reply[3] == 2 && reply[7] == 1 && memcmp(reply + 14, record, length) == 0);
    stage[16] ^= 1;
    CHECK(benchmark_modbus_pdu(&state, &counts, stage, sizeof(stage), reply) == 5);
    CHECK(benchmark_modbus_pdu(&state, &counts, commit, sizeof(commit), reply) == 2);
    CHECK(benchmark_modbus_pdu(&state, &counts, read, sizeof(read), reply) == sizeof(reply));
    CHECK(reply[3] == 2 && reply[7] == 1 && memcmp(reply + 14, record, length) == 0);
    CHECK(benchmark_modbus_pdu(&state, &counts, stage, sizeof(stage), reply) == 5);
    commit[9] = 2;
    CHECK(benchmark_modbus_pdu(&state, &counts, commit, sizeof(commit), reply) == 5);
    CHECK(benchmark_modbus_pdu(&state, &counts, read, sizeof(read), reply) == sizeof(reply));
    CHECK(reply[3] == 3 && reply[7] == 2 && counts.invalid_records == 1);
    return 0;
}

int main(void)
{
    uint8_t request[BENCHMARK_ATR_MAX_RECORD];
    uint8_t invalid[sizeof(request)];
    size_t length = benchmark_atr_encode(9, 192, 128, request, sizeof(request));
    benchmark_counts counts = {0};
    capture out = {0};
    CHECK(length == sizeof(request));
    CHECK(check_serial(request, length) == 0);
    CHECK(check_tcp(request, length) == 0);
    CHECK(check_modbus(request, length) == 0);
    CHECK(benchmark_respond(&counts, request, length, collect, &out));
    CHECK(out.calls == 1 && out.length == length && memcmp(out.bytes, request, length) == 0);

    memcpy(invalid, request, length);
    invalid[8] ^= 1;
    CHECK(benchmark_respond(&counts, invalid, length, collect, &out));
    uint16_t crc = atr_crc16(invalid, length - 2);
    invalid[length - 2] = (uint8_t)(crc >> 8);
    invalid[length - 1] = (uint8_t)crc;
    CHECK(atr_validate(invalid, length));
    CHECK(benchmark_respond(&counts, invalid, length, collect, &out));
    CHECK(benchmark_respond(&counts, request, length - 1, collect, &out));
    CHECK(out.calls == 1 && counts.valid_records == 1 && counts.invalid_records == 3);

    out.fail = true;
    CHECK(!benchmark_respond(&counts, request, length, collect, &out));
    CHECK(counts.valid_records == 2 && counts.tx_errors == 1 && counts.framing_errors == 0);
    return 0;
}
