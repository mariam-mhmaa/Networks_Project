#include "serial_frames.h"

#include "driver/uart.h"
#include "esp_err.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

static benchmark_serial_frames serial_frames;

const benchmark_counts *benchmark_serial_counts(void)
{
    return &serial_frames.counts;
}

static bool send_uart(const uint8_t *bytes, size_t size, void *context)
{
    (void)context;
    size_t space = 0;
    return uart_get_tx_buffer_free_size(UART_NUM_0, &space) == ESP_OK && space >= size &&
           uart_write_bytes(UART_NUM_0, bytes, size) == (int)size;
}

static void serial_task(void *context)
{
    (void)context;
    uint8_t bytes[256];
    for (;;) {
        int length = uart_read_bytes(UART_NUM_0, bytes, sizeof(bytes), 1);
        if (length > 0) benchmark_serial_feed(&serial_frames, bytes, (size_t)length, send_uart, NULL);
        if (length < 0) {
            ++serial_frames.counts.framing_errors;
            vTaskDelay(1);
        }
    }
}

void benchmark_start_serial(void)
{
    const uart_config_t config = {
        .baud_rate = CONFIG_BENCHMARK_UART_BAUD,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    ESP_ERROR_CHECK(uart_param_config(UART_NUM_0, &config));
    /* The ESP32 board's USB-to-UART bridge is wired to U0TXD/U0RXD. */
    ESP_ERROR_CHECK(uart_set_pin(UART_NUM_0, 1, 3, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
    ESP_ERROR_CHECK(uart_driver_install(UART_NUM_0, 2048, 2048, 0, NULL, 0));
    ESP_ERROR_CHECK(xTaskCreate(serial_task, "benchmark_uart", 4096, NULL, 6, NULL) == pdPASS
                    ? ESP_OK : ESP_ERR_NO_MEM);
}
