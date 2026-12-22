#include "mailbox.h"
#include <string.h>

static unsigned calls;

bool s_protocol_receive(const uint8_t *data, size_t size, void *context) {
    (void)context;
    if (size != 5 || memcmp(data, "bytes", size)) return false;
    ++calls;
    return true;
}

int main(void) {
    b_mailbox mailbox = {.connected = true};
    s_protocol *protocol = NULL;
    uint8_t out[256];
    const uint8_t open[] = {16,0,0,0,3,6,0,0,0,1,0,5};
    const uint8_t body[] = {16,0,16,0,3,6,'b','y','t','e','s',0};
    const uint8_t commit[] = {16,2,88,0,2,4,0,0,0,1};
    const uint8_t read[] = {3,2,144,0,3};
    const uint8_t take[] = {16,4,176,0,2,4,0,0,0,1};
    if (b_mailbox_pdu(&mailbox, protocol, open, sizeof(open), out) != 5 ||
        b_mailbox_pdu(&mailbox, protocol, commit, sizeof(commit), out) != 2 || calls) return 1;
    if (b_mailbox_pdu(&mailbox, protocol, open, sizeof(open), out) != 5 ||
        b_mailbox_pdu(&mailbox, protocol, body, sizeof(body), out) != 5 ||
        b_mailbox_pdu(&mailbox, protocol, commit, sizeof(commit), out) != 5 || calls != 1 ||
        b_mailbox_pdu(&mailbox, protocol, commit, sizeof(commit), out) != 2 || calls != 1) return 2;
    if (!b_mailbox_emit((const uint8_t *)"hello", 5, &mailbox) ||
        b_mailbox_pdu(&mailbox, protocol, take, sizeof(take), out) != 2 ||
        b_mailbox_pdu(&mailbox, protocol, read, sizeof(read), out) != 8 ||
        memcmp(out + 2, "hello\0", 6) ||
        b_mailbox_pdu(&mailbox, protocol, take, sizeof(take), out) != 5 || mailbox.count) return 3;
    return 0;
}
