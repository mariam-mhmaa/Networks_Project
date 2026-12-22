#include "network.h"

#include <stdatomic.h>
#include <unistd.h>

#include "esp_event.h"
#include "esp_netif.h"
#include "esp_random.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include "nvs_flash.h"
#include "sdkconfig.h"

#define NETWORK_READY BIT0
static EventGroupHandle_t network_events;
static atomic_uint generation;
static uint32_t boot_id;

uint32_t benchmark_boot_identity(void)
{
    return boot_id;
}

static void wifi_event(void *context, esp_event_base_t base, int32_t id, void *event)
{
    (void)context;
    (void)event;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        (void)esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        xEventGroupClearBits(network_events, NETWORK_READY);
        atomic_fetch_add(&generation, 1);
        (void)esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        atomic_fetch_add(&generation, 1);
        xEventGroupSetBits(network_events, NETWORK_READY);
    }
}

bool benchmark_network_ready(void)
{
    return (xEventGroupGetBits(network_events) & NETWORK_READY) != 0;
}

unsigned benchmark_network_generation(void)
{
    return atomic_load(&generation);
}

int benchmark_bound_socket(int type, uint16_t port)
{
    int fd = socket(AF_INET, type, 0);
    if (fd < 0) return -1;
    const int reuse = 1;
    const struct sockaddr_in address = {
        .sin_family = AF_INET,
        .sin_port = htons(port),
        .sin_addr.s_addr = htonl(INADDR_ANY),
    };
    if (setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof(reuse)) < 0 ||
        bind(fd, (const struct sockaddr *)&address, sizeof(address)) < 0) {
        close(fd);
        return -1;
    }
    return fd;
}

int benchmark_socket_wait(int fd, bool write, unsigned timeout_ms)
{
    fd_set fds;
    FD_ZERO(&fds);
    FD_SET(fd, &fds);
    struct timeval timeout = { .tv_sec = (long)(timeout_ms / 1000),
                               .tv_usec = (long)(timeout_ms % 1000) * 1000 };
    return select(fd + 1, write ? NULL : &fds, write ? &fds : NULL, NULL, &timeout);
}

void benchmark_start_network(void)
{
    wifi_config_t wifi = {
        .sta = {
            .ssid = CONFIG_BENCHMARK_WIFI_SSID,
            .password = CONFIG_BENCHMARK_WIFI_PASSWORD,
            .threshold.authmode = WIFI_AUTH_WPA2_PSK,
        },
    };
    if (!wifi.sta.ssid[0] || sizeof(CONFIG_BENCHMARK_WIFI_PASSWORD) < 9) return;
    boot_id = esp_random();

    network_events = xEventGroupCreate();
    ESP_ERROR_CHECK(network_events ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    ESP_ERROR_CHECK(esp_netif_create_default_wifi_sta() ? ESP_OK : ESP_ERR_NO_MEM);

    const wifi_init_config_t config = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&config));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_event, NULL));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifi));
    ESP_ERROR_CHECK(esp_wifi_start());
#ifdef CONFIG_BENCHMARK_TCP
    ESP_ERROR_CHECK(xTaskCreate(benchmark_tcp_task, "benchmark_tcp", 4096, NULL, 5, NULL) == pdPASS
                    ? ESP_OK : ESP_ERR_NO_MEM);
#endif
#ifdef CONFIG_BENCHMARK_UDP
    ESP_ERROR_CHECK(xTaskCreate(benchmark_udp_task, "benchmark_udp", 4096, NULL, 5, NULL) == pdPASS
                    ? ESP_OK : ESP_ERR_NO_MEM);
#endif
#ifdef CONFIG_BENCHMARK_MQTT
    ESP_ERROR_CHECK(xTaskCreate(benchmark_mqtt_task, "benchmark_mqtt", 6144, NULL, 5, NULL) == pdPASS
                    ? ESP_OK : ESP_ERR_NO_MEM);
#endif
#ifdef CONFIG_BENCHMARK_MODBUS
    ESP_ERROR_CHECK(xTaskCreate(benchmark_modbus_task, "benchmark_modbus", 4096, NULL, 5, NULL) == pdPASS
                    ? ESP_OK : ESP_ERR_NO_MEM);
#endif
#ifdef CONFIG_BENCHMARK_DIAGNOSTICS
    ESP_ERROR_CHECK(xTaskCreate(benchmark_diagnostics_task, "benchmark_diag", 3072, NULL, 4, NULL) == pdPASS
                    ? ESP_OK : ESP_ERR_NO_MEM);
#endif
}
