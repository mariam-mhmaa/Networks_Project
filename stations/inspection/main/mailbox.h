#pragma once
#include "inspection_protocol.h"

#define B_MAIL_CHUNK 224
#define B_MAIL_SLOTS 8
typedef struct {
    uint8_t bytes[S_PAYLOAD_MAX];
    uint16_t length;
    uint32_t token;
} b_mail_record;
typedef struct {
    b_mail_record staged, events[B_MAIL_SLOTS];
    unsigned filled, read_through, head, count;
    bool connected;
    uint32_t committed, issued;
} b_mailbox;

bool b_mailbox_emit(const uint8_t *, size_t, void *);
size_t b_mailbox_pdu(b_mailbox *, s_protocol *, const uint8_t *, size_t, uint8_t *);
void b_modbus_run(s_protocol *, bool (*ready)(void));
