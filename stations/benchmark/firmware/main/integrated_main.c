/* A software restart establishes a fresh boot and releases the previous mode's resources. */
#include "../../../production/firmware/main/serial_service.h"
#include "responder.h"
#include "network.h"
#include "serial_frames.h"
#include "bootloader_random.h"
#include "driver/uart.h"
#include "esp_random.h"
#include "esp_heap_caps.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs_flash.h"
#include "sdkconfig.h"
#include <string.h>

static a_serial *production;
static slip_decoder_t decoder;
static benchmark_counts counts;
static bool benchmark_mode;
static nvs_handle_t mode_storage;

const benchmark_counts *benchmark_serial_counts(void) {
    return &counts;
}

static bool send_record(const uint8_t *record, size_t length, void *context) {
    (void)context;
    uint8_t wire[BENCHMARK_SLIP_MAX];
    size_t size = slip_encode(record, length, wire, sizeof(wire));
    size_t available = 0;
    return size && uart_get_tx_buffer_free_size(UART_NUM_0, &available) == ESP_OK &&
           available >= size && uart_write_bytes(UART_NUM_0, wire, size) == (int)size;
}

static void control(uint8_t *record, size_t length) {
    if (length != 30 || memcmp(record + 8, "M2A", 3)) return;
    uint8_t command = record[11];
    if (command != '?' && command != 'P' && command != 'B') return;
    bool change = command != '?' && ((command == 'B') != benchmark_mode);
    bool safe = !change || benchmark_mode || (!production->protocol.app.run_open && !production->protocol.app.active);
    if (safe && change) {
        safe = nvs_set_u8(mode_storage, "benchmark", command == 'B') == ESP_OK &&
               nvs_commit(mode_storage) == ESP_OK;
    }
    memcpy(record + 8, "M2R", 3);
    record[11] = safe ? (command == '?' ? (benchmark_mode ? 'B' : 'P') : command) : '!';
    uint16_t crc = atr_crc16(record, length - 2);
    record[length - 2] = (uint8_t)(crc >> 8); record[length - 1] = (uint8_t)crc;
    (void)send_record(record, length, NULL);
    if (safe && change) {
        (void)uart_wait_tx_done(UART_NUM_0, pdMS_TO_TICKS(150));
        esp_restart();
    }
}

static void receive_uart(const uint8_t *bytes, size_t size) {
    for (size_t i = 0; i < size; ++i) {
        size_t length = 0;
        int state = slip_feed(&decoder, bytes[i], &length);
        if (state < 0) ++counts.framing_errors;
        if (state != 1) continue;
        uint8_t *record = decoder.data;
        bool zero = length >= 2 && !record[0] && !record[1];
        if (zero && length >= 10 && record[2] == 255 && record[3] == 255 &&
            record[4] == 255 && record[5] == 254) {
            if (atr_validate(record, length)) control(record, length);
        } else if (benchmark_mode) {
            benchmark_respond(&counts, record, length, send_record, NULL);
        } else if (zero && atr_validate(record, length)) {
            production->protocol.request_seq = (uint32_t)record[2] << 24 | (uint32_t)record[3] << 16 |
                                               (uint32_t)record[4] << 8 | record[5];
            if (production->protocol.request_seq) {
                (void)s_protocol_receive(record + 8, length - 10, &production->protocol);
            }
        }
    }
}

void app_main(void) {
    if (!protocol_self_test()) return;
    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(nvs_open("mct431-mode", NVS_READWRITE, &mode_storage));
    uint8_t selected = 0;
    esp_err_t stored = nvs_get_u8(mode_storage, "benchmark", &selected);
    if (stored != ESP_ERR_NVS_NOT_FOUND) ESP_ERROR_CHECK(stored);
    benchmark_mode = selected == 1;
    const uart_config_t config = {.baud_rate = 115200, .data_bits = UART_DATA_8_BITS,
                                 .parity = UART_PARITY_DISABLE, .stop_bits = UART_STOP_BITS_1,
                                 .flow_ctrl = UART_HW_FLOWCTRL_DISABLE, .source_clk = UART_SCLK_DEFAULT};
    ESP_ERROR_CHECK(uart_param_config(UART_NUM_0, &config));
    ESP_ERROR_CHECK(uart_set_pin(UART_NUM_0, 1, 3, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
    ESP_ERROR_CHECK(uart_driver_install(UART_NUM_0, 4096, 4096, 0, NULL, 0));
    if (benchmark_mode) {
#if CONFIG_BENCHMARK_WIFI
        benchmark_start_network();
#endif
    } else {
        production = heap_caps_calloc(1, sizeof(*production), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
        ESP_ERROR_CHECK(production ? ESP_OK : ESP_ERR_NO_MEM);
        uint8_t random[16];
        char boot[33];
        static const char hex[] = "0123456789abcdef";
        bootloader_random_enable();
        esp_fill_random(random, sizeof(random));
        bootloader_random_disable();
        for (unsigned i = 0; i < 16; ++i) {
            boot[2*i] = hex[random[i] >> 4]; boot[2*i+1] = hex[random[i] & 15u];
        }
        boot[32] = 0;
        a_serial_init(production, boot);
    }
    for (;;) {
        uint8_t bytes[256];
        if (!benchmark_mode) s_protocol_tick(&production->protocol, (uint64_t)esp_timer_get_time() / 1000);
        int count = uart_read_bytes(UART_NUM_0, bytes, sizeof(bytes), pdMS_TO_TICKS(2));
        if (count > 0) receive_uart(bytes, (size_t)count);
        if (!benchmark_mode) {
            const uint8_t *out;
            size_t length, available;
            if (a_serial_front(production, &out, &length) &&
                uart_get_tx_buffer_free_size(UART_NUM_0, &available) == ESP_OK && available >= length &&
                uart_write_bytes(UART_NUM_0, out, length) == (int)length) a_serial_sent(production);
        }
    }
}
