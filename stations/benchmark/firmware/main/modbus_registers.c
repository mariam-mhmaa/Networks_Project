#include "modbus_registers.h"

#include <string.h>

static unsigned get16(const uint8_t *bytes)
{
    return (unsigned)bytes[0] << 8 | bytes[1];
}

static uint32_t get32(const uint8_t *bytes)
{
    return (uint32_t)get16(bytes) << 16 | get16(bytes + 2);
}

static void put32(uint8_t *bytes, uint32_t number)
{
    for (unsigned i = 0; i < 4; ++i) bytes[i] = (uint8_t)(number >> (24 - 8 * i));
}

static bool save_echo(const uint8_t *record, size_t length, void *context)
{
    uint8_t *response = context;
    response[1] = 2;
    response[7] = (uint8_t)length;
    memcpy(response + 12, record, length);
    return true;
}

static bool commit(benchmark_modbus *state, benchmark_counts *counts, uint32_t token)
{
    bool staged = state->staged;
    state->staged = false;
    if (!staged || state->response_pending || token <= state->token) return false;
    state->token = token;
    memset(state->response, 0, sizeof(state->response));
    state->response[1] = 3;
    put32(state->response + 2, token);
    memcpy(state->response + 8, state->request + 2, 4);
    state->response_pending = true;
    return benchmark_respond(counts, state->request, state->length, save_echo, state->response);
}

size_t benchmark_modbus_pdu(benchmark_modbus *state, benchmark_counts *counts,
                            const uint8_t *request, size_t size, uint8_t *reply)
{
    unsigned function = size ? request[0] : 0;
    unsigned address = size >= 5 ? get16(request + 1) : 0;
    unsigned words = size >= 5 ? get16(request + 3) : 0;
    unsigned error = 1;
    if (function == 3 && size == 5) {
        reply[0] = 3;
        if (address == MODBUS_RESPONSE && words == MODBUS_RESPONSE_WORDS) {
            reply[1] = sizeof(state->response);
            memcpy(reply + 2, state->response, sizeof(state->response));
            state->response_pending = false;
            return 2 + sizeof(state->response);
        }
        if (address == MODBUS_COUNTERS && words == 8) {
            reply[1] = 16;
            put32(reply + 2, counts->valid_records);
            put32(reply + 6, counts->invalid_records);
            put32(reply + 10, counts->framing_errors);
            put32(reply + 14, counts->tx_errors);
            return 18;
        }
        error = 2;
    } else if (function == 16) {
        bool written = false;
        error = 3;
        if (size >= 6 && request[5] == 2 * words && size == 6 + 2 * words) {
            if (address == MODBUS_STAGE && words == MODBUS_STAGE_WORDS) {
                state->length = get16(request + 6);
                state->staged = state->length >= 26 && state->length <= BENCHMARK_ATR_MAX_RECORD;
                memcpy(state->request, request + 8, sizeof(state->request));
                written = state->staged;
            } else if (address == MODBUS_COMMIT && words == 2) {
                written = commit(state, counts, get32(request + 6));
            } else {
                error = 2;
            }
        }
        if (written) {
            memcpy(reply, request, 5);
            return 5;
        }
        state->staged = false;
    }
    ++counts->framing_errors;
    reply[0] = (uint8_t)(function | 128);
    reply[1] = (uint8_t)error;
    return 2;
}
