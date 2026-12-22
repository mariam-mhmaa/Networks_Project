#include "network.h"
#include "responder.h"

#include <string.h>
#include <unistd.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include "sdkconfig.h"

enum { SAMPLE_BYTES = 100 };

static void store32(uint8_t *wire, uint32_t value)
{
    for (unsigned i = 0; i < 4; ++i) wire[i] = (uint8_t)(value >> (24 - 8 * i));
}

static void snapshot(uint8_t *wire)
{
    const benchmark_counts *profiles[5] = {
#if defined(CONFIG_BENCHMARK_SERIAL) || defined(CONFIG_BENCHMARK_INTEGRATED)
        [0] = benchmark_serial_counts(),
#endif
#ifdef CONFIG_BENCHMARK_TCP
        [1] = benchmark_tcp_counts(),
#endif
#ifdef CONFIG_BENCHMARK_UDP
        [2] = benchmark_udp_counts(),
#endif
#ifdef CONFIG_BENCHMARK_MQTT
        [3] = benchmark_mqtt_counts(),
#endif
#ifdef CONFIG_BENCHMARK_MODBUS
        [4] = benchmark_modbus_counts(),
#endif
    };
    unsigned mask = 0;
    memset(wire + 20, 0, 80);
    for (unsigned i = 0; i < 5; ++i) {
        const benchmark_counts *counts = profiles[i];
        if (counts) {
            mask |= 1u << i;
            store32(wire + 20 + 16 * i, counts->valid_records);
            store32(wire + 24 + 16 * i, counts->invalid_records);
            store32(wire + 28 + 16 * i, counts->framing_errors);
            store32(wire + 32 + 16 * i, counts->tx_errors);
        }
    }
    store32(wire + 12, benchmark_boot_identity());
    store32(wire + 16, mask);
}

void benchmark_diagnostics_task(void *context)
{
    (void)context;
    for (;;) {
        if (benchmark_network_ready()) {
            unsigned generation = benchmark_network_generation();
            int fd = benchmark_bound_socket(SOCK_DGRAM, CONFIG_BENCHMARK_DIAGNOSTIC_PORT);
            if (fd >= 0) {
                while (benchmark_network_ready() && generation == benchmark_network_generation()) {
                    int ready = benchmark_socket_wait(fd, false, 100);
                    if (ready < 0) break;
                    if (!ready) continue;
                    uint8_t wire[SAMPLE_BYTES + 1];
                    struct sockaddr_in peer;
                    socklen_t peer_size = sizeof(peer);
                    int size = recvfrom(fd, wire, sizeof(wire), MSG_DONTWAIT,
                                        (struct sockaddr *)&peer, &peer_size);
                    if (size != SAMPLE_BYTES || memcmp(wire, "MCT4", 4)) continue;
                    snapshot(wire);
                    (void)sendto(fd, wire, SAMPLE_BYTES, MSG_DONTWAIT, (struct sockaddr *)&peer, peer_size);
                }
                close(fd);
            }
        }
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}
