#include "network.h"
#include "modbus_registers.h"

#include <unistd.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include "sdkconfig.h"

static benchmark_counts counts;

const benchmark_counts *benchmark_modbus_counts(void)
{
    return &counts;
}

static bool transfer(int fd, uint8_t *bytes, size_t length, bool sending)
{
    while (length) {
        int used = sending ? send(fd, bytes, length, 0) : recv(fd, bytes, length, 0);
        if (used <= 0) return false;
        bytes += used;
        length -= (size_t)used;
    }
    return true;
}

static void serve(int fd, unsigned generation)
{
    const struct timeval timeout = {.tv_sec = 1};
    if (setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)) < 0 ||
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout)) < 0) return;
    benchmark_modbus state = {0};
    uint8_t frame[260], response[260];
    while (benchmark_network_ready() && generation == benchmark_network_generation()) {
        int ready = benchmark_socket_wait(fd, false, 100);
        if (ready < 0) break;
        if (!ready) continue;
        if (!transfer(fd, frame, 7, false)) break;
        size_t length = (size_t)frame[4] << 8 | frame[5];
        if (frame[2] || frame[3] || frame[6] != 1 || length < 2 || length > 254 ||
            !transfer(fd, frame + 7, length - 1, false)) {
            ++counts.framing_errors;
            break;
        }
        size_t size = benchmark_modbus_pdu(&state, &counts, frame + 7, length - 1, response + 7);
        response[0] = frame[0];
        response[1] = frame[1];
        response[2] = response[3] = response[4] = 0;
        response[5] = (uint8_t)(size + 1);
        response[6] = frame[6];
        if (!transfer(fd, response, size + 7, true)) {
            ++counts.tx_errors;
            break;
        }
    }
}

void benchmark_modbus_task(void *context)
{
    (void)context;
    for (;;) {
        if (benchmark_network_ready()) {
            unsigned generation = benchmark_network_generation();
            int listener = benchmark_bound_socket(SOCK_STREAM, CONFIG_BENCHMARK_MODBUS_PORT);
            if (listener >= 0) {
                if (listen(listener, 1) == 0) {
                    while (benchmark_network_ready() && generation == benchmark_network_generation()) {
                        int ready = benchmark_socket_wait(listener, false, 100);
                        if (ready < 0) break;
                        if (!ready) continue;
                        int fd = accept(listener, NULL, NULL);
                        if (fd < 0) break;
                        serve(fd, generation);
                        close(fd);
                    }
                }
                close(listener);
            }
        }
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}
