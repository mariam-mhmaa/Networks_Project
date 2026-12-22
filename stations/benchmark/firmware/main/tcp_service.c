#include "network.h"
#include "tcp_frames.h"

#include <fcntl.h>
#include <unistd.h>

#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include "sdkconfig.h"

static benchmark_counts tcp_counts;

const benchmark_counts *benchmark_tcp_counts(void)
{
    return &tcp_counts;
}

static bool send_tcp(const uint8_t *bytes, size_t size, void *context)
{
    int fd = *(int *)context;
    int64_t deadline = esp_timer_get_time() + 1000LL * CONFIG_BENCHMARK_TCP_IO_MS;
    while (size) {
        int64_t remaining = deadline - esp_timer_get_time();
        if (remaining <= 0 || benchmark_socket_wait(fd, true, (unsigned)((remaining + 999) / 1000)) != 1) {
            return false;
        }
        int sent = send(fd, bytes, size, 0);
        if (sent <= 0) return false;
        size -= (size_t)sent;
        bytes += sent;
    }
    return true;
}

static void serve_client(int fd, unsigned generation)
{
    const int nodelay = 1;
    if (fcntl(fd, F_SETFL, O_NONBLOCK) < 0 ||
        setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &nodelay, sizeof(nodelay)) < 0) return;

    benchmark_tcp_frames reader = {0};
    int64_t partial_since = 0;
    while (benchmark_network_ready() && generation == benchmark_network_generation()) {
        int ready = benchmark_socket_wait(fd, false, 50);
        if (ready < 0) return;
        if (reader.prefix_used && esp_timer_get_time() - partial_since >= 1000LL * CONFIG_BENCHMARK_TCP_IO_MS) {
            ++tcp_counts.framing_errors;
            return;
        }
        if (!ready) continue;
        uint8_t bytes[256];
        int received = recv(fd, bytes, sizeof(bytes), 0);
        if (received <= 0) {
            if (reader.prefix_used) ++tcp_counts.framing_errors;
            return;
        }
        bool was_partial = reader.prefix_used != 0;
        uint32_t completed = reader.completed;
        if (!benchmark_tcp_feed(&reader, &tcp_counts, bytes, (size_t)received, send_tcp, &fd)) return;
        if (reader.prefix_used && (!was_partial || reader.completed != completed)) {
            partial_since = esp_timer_get_time();
        }
    }
}

void benchmark_tcp_task(void *context)
{
    (void)context;
    for (;;) {
        if (benchmark_network_ready()) {
            unsigned generation = benchmark_network_generation();
            int listener = benchmark_bound_socket(SOCK_STREAM, CONFIG_BENCHMARK_TCP_PORT);
            if (listener >= 0) {
                if (listen(listener, 1) == 0) {
                    while (benchmark_network_ready() && generation == benchmark_network_generation()) {
                        int ready = benchmark_socket_wait(listener, false, 100);
                        if (ready < 0) break;
                        if (ready == 0) continue;
                        int client = accept(listener, NULL, NULL);
                        if (client < 0) break;
                        serve_client(client, generation);
                        close(client);
                    }
                }
                close(listener);
            }
        }
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}
