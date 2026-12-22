#ifndef MCT431_BENCHMARK_NETWORK_H
#define MCT431_BENCHMARK_NETWORK_H

#include <stdbool.h>
#include <stdint.h>

void benchmark_start_network(void);
void benchmark_tcp_task(void *context);
void benchmark_udp_task(void *context);
void benchmark_mqtt_task(void *context);
void benchmark_modbus_task(void *context);
void benchmark_diagnostics_task(void *context);
bool benchmark_network_ready(void);
unsigned benchmark_network_generation(void);
uint32_t benchmark_boot_identity(void);
int benchmark_bound_socket(int type, uint16_t port);
int benchmark_socket_wait(int fd, bool write, unsigned timeout_ms);

#endif
