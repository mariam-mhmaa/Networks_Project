#include "mailbox.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include "sdkconfig.h"
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>

/* Use bounded nonblocking turns so inspection timers keep running on partial frames. */
void b_modbus_run(s_protocol *protocol, bool (*ready)(void)) {
    static b_mailbox mail;
    int listener = -1, client = -1;
    uint8_t frame[260], reply[260];
    size_t used = 0, required = 7, output = 0, written = 0;
    uint64_t last = 0;
    const struct sockaddr_in local = {.sin_family = AF_INET, .sin_port = htons(CONFIG_INSPECTION_MODBUS_PORT)};
    protocol->send = b_mailbox_emit;
    protocol->io = &mail;
    for (;;) {
        uint64_t now = (uint64_t)esp_timer_get_time() / 1000;
        s_protocol_tick(protocol, now);
        if (!ready()) {
            if (client >= 0) close(client);
            if (listener >= 0) close(listener);
            listener = client = -1;
            mail.connected = false;
        } else if (listener < 0) {
            listener = socket(AF_INET, SOCK_STREAM, 0);
            int reuse = 1;
            if (listener >= 0 && (setsockopt(listener, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof(reuse)) < 0 ||
                fcntl(listener, F_SETFL, O_NONBLOCK) < 0 ||
                bind(listener, (const struct sockaddr *)&local, sizeof(local)) < 0 || listen(listener, 1) < 0)) {
                close(listener);
                listener = -1;
            }
        } else if (client < 0) {
            client = accept(listener, NULL, NULL);
            if (client >= 0 && fcntl(client, F_SETFL, O_NONBLOCK) < 0) {
                close(client);
                client = -1;
            }
            if (client >= 0) {
                mail = (b_mailbox){.connected = true};
                used = written = output = 0;
                required = 7;
                last = now;
                protocol->next_heartbeat = 0;
            }
        } else {
            bool failed = now - last > 3000;
            if (!failed && output) {
                int n = send(client, reply + written, output - written, 0);
                if (n > 0) {
                    written += (size_t)n;
                    if (written == output) written = output = 0;
                } else if (!n || (errno != EWOULDBLOCK && errno != EAGAIN)) failed = true;
            } else if (!failed) {
                int n = recv(client, frame + used, required - used, 0);
                if (n > 0) {
                    used += (size_t)n;
                    if (used == 7 && required == 7) {
                        unsigned length = (unsigned)frame[4] << 8 | frame[5];
                        failed = frame[2] || frame[3] || frame[6] != 1 || length < 2 || length > 254;
                        required = 6u + length;
                    }
                    if (!failed && used == required) {
                        output = 7 + b_mailbox_pdu(&mail, protocol, frame + 7, used - 7, reply + 7);
                        reply[0] = frame[0]; reply[1] = frame[1];
                        reply[2] = reply[3] = reply[4] = 0;
                        reply[5] = (uint8_t)(output - 6);
                        reply[6] = 1;
                        used = 0; required = 7; last = now;
                    }
                } else if (!n || (errno != EWOULDBLOCK && errno != EAGAIN)) failed = true;
            }
            if (failed) {
                close(client);
                client = -1;
                mail.connected = false;
            }
        }
        vTaskDelay(1);
    }
}
