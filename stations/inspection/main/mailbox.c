#include "mailbox.h"
#include <string.h>

static unsigned word(const uint8_t *data) {
    return (unsigned)data[0] << 8 | data[1];
}
static uint32_t dword(const uint8_t *data) {
    return (uint32_t)word(data) << 16 | word(data + 2);
}
static void put32(uint8_t *data, uint32_t value) {
    for (unsigned i = 0; i < 4; ++i) data[i] = (uint8_t)(value >> (24 - 8 * i));
}
bool b_mailbox_emit(const uint8_t *bytes, size_t size, void *context) {
    b_mailbox *mail = context;
    if (!mail->connected || !size || size > S_PAYLOAD_MAX || mail->count == B_MAIL_SLOTS ||
        mail->issued == UINT32_MAX) return false;
    b_mail_record *record = &mail->events[(mail->head + mail->count) % B_MAIL_SLOTS];
    memcpy(record->bytes, bytes, size);
    record->length = (uint16_t)size;
    record->token = ++mail->issued;
    ++mail->count;
    return true;
}
static bool write_block(b_mailbox *mail, s_protocol *protocol, unsigned address, unsigned words, const uint8_t *data) {
    if (address == 0 && words == 3) {
        uint32_t token = dword(data);
        unsigned length = word(data + 4);
        mail->staged.token = 0;
        mail->filled = 0;
        if (token <= mail->committed || !length || length > S_PAYLOAD_MAX) return false;
        mail->staged.token = token;
        mail->staged.length = (uint16_t)length;
        return true;
    }
    if (address == 600 && words == 2) {
        uint32_t token = mail->staged.token;
        mail->staged.token = 0;
        if (!token || dword(data) != token || mail->filled != mail->staged.length) return false;
        mail->committed = token;
        return s_protocol_receive(mail->staged.bytes, mail->staged.length, protocol);
    }
    if (address == 1200 && words == 2) {
        if (!mail->count || mail->events[mail->head].token != dword(data) ||
            mail->read_through < mail->events[mail->head].length) return false;
        mail->head = (mail->head + 1) % B_MAIL_SLOTS;
        --mail->count;
        mail->read_through = 0;
        return true;
    }
    unsigned offset = mail->filled;
    unsigned left = mail->staged.length - offset;
    unsigned count = left < B_MAIL_CHUNK ? left : B_MAIL_CHUNK;
    if (!mail->staged.token || !count || address != 16 + offset / 2 || words != (count + 1) / 2) {
        mail->staged.token = 0;
        return false;
    }
    memcpy(mail->staged.bytes + offset, data, count);
    mail->filled += count;
    return true;
}
size_t b_mailbox_pdu(b_mailbox *mail, s_protocol *protocol, const uint8_t *pdu, size_t size, uint8_t *reply) {
    unsigned fn = size ? pdu[0] : 0;
    unsigned address = size >= 5 ? word(pdu + 1) : 0;
    unsigned words = size >= 5 ? word(pdu + 3) : 0;
    b_mail_record *record = mail->count ? &mail->events[mail->head] : NULL;
    if (fn == 3 && size == 5) {
        reply[0] = 3;
        if (address == 640 && words == 3) {
            reply[1] = 6;
            put32(reply + 2, record ? record->token : 0);
            reply[6] = record ? (uint8_t)(record->length >> 8) : 0;
            reply[7] = record ? (uint8_t)record->length : 0;
            return 8;
        }
        if (record && address >= 656 && address < 1168 && words && words <= 112) {
            unsigned offset = 2 * (address - 656);
            unsigned bytes = 2 * words;
            if (offset <= mail->read_through && offset < record->length &&
                offset + bytes <= ((record->length + 1u) & ~1u)) {
                reply[1] = (uint8_t)bytes;
                unsigned available = record->length - offset;
                memcpy(reply + 2, record->bytes + offset, bytes < available ? bytes : available);
                if (bytes > available) reply[1 + bytes] = 0;
                if (offset + bytes > mail->read_through) mail->read_through = offset + bytes;
                return 2 + bytes;
            }
        }
    }
    if (fn == 16 && size >= 6 && size == 6 + 2 * words && pdu[5] == 2 * words &&
        write_block(mail, protocol, address, words, pdu + 6)) {
        memcpy(reply, pdu, 5);
        return 5;
    }
    if (fn == 16) mail->staged.token = 0;
    reply[0] = (uint8_t)(fn | 128);
    reply[1] = (fn == 3 || fn == 16) ? 3 : 1;
    return 2;
}
