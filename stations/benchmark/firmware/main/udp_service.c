#include "network.h"
#include "responder.h"

#include <fcntl.h>
#include <unistd.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include "sdkconfig.h"

typedef struct {
    int fd;
    struct sockaddr_in source;
} udp_output;

static benchmark_counts udp_counts;

const benchmark_counts *benchmark_udp_counts(void)
{
    return &udp_counts;
}

static bool send_udp(const uint8_t *bytes, size_t size, void *context)
{
    udp_output *output = context;
    return sendto(output->fd, bytes, size, 0, (const struct sockaddr *)&output->source,
                  sizeof(output->source)) == (int)size;
}

static void serve_udp(int fd, unsigned generation)
{
    if (fcntl(fd, F_SETFL, O_NONBLOCK) < 0) return;
    while (benchmark_network_ready() && generation == benchmark_network_generation()) {
        int ready = benchmark_socket_wait(fd, false, 100);
        if (ready < 0) return;
        if (!ready) continue;
        /* One extra byte detects datagrams truncated by the receive buffer. */
        uint8_t bytes[BENCHMARK_ATR_MAX_RECORD + 1];
        udp_output output = { .fd = fd };
        socklen_t source_size = sizeof(output.source);
        int size = recvfrom(fd, bytes, sizeof(bytes), 0, (struct sockaddr *)&output.source, &source_size);
        if (size < 0) return;
        uint32_t source = ntohl(output.source.sin_addr.s_addr);
        if (source_size != sizeof(output.source) || output.source.sin_family != AF_INET ||
            !output.source.sin_port || !source || source == UINT32_MAX ||
            (source & 0xf0000000u) == 0xe0000000u) {
            ++udp_counts.framing_errors;
            continue;
        }
        benchmark_respond(&udp_counts, bytes, (size_t)size, send_udp, &output);
    }
}

void benchmark_udp_task(void *context)
{
    (void)context;
    for (;;) {
        if (benchmark_network_ready()) {
            unsigned generation = benchmark_network_generation();
            int fd = benchmark_bound_socket(SOCK_DGRAM, CONFIG_BENCHMARK_UDP_PORT);
            if (fd >= 0) {
                serve_udp(fd, generation);
                close(fd);
            }
        }
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}
