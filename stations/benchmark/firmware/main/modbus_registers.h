#ifndef MCT431_BENCHMARK_MODBUS_REGISTERS_H
#define MCT431_BENCHMARK_MODBUS_REGISTERS_H

#include "responder.h"

#define MODBUS_STAGE 0
#define MODBUS_COMMIT 80
#define MODBUS_RESPONSE 96
#define MODBUS_COUNTERS 176
#define MODBUS_STAGE_WORDS 70
#define MODBUS_RESPONSE_WORDS 75

typedef struct {
    uint8_t request[BENCHMARK_ATR_MAX_RECORD];
    size_t length;
    bool staged;
    bool response_pending;
    uint32_t token;
    uint8_t response[2 * MODBUS_RESPONSE_WORDS];
} benchmark_modbus;

/* Handle one FC03/FC16 PDU for a single TCP connection. Reply capacity is at least 152. */
size_t benchmark_modbus_pdu(benchmark_modbus *state, benchmark_counts *counts,
                            const uint8_t *request, size_t size, uint8_t *reply);

#endif
