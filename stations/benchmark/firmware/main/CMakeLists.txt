set(ROOT "${CMAKE_CURRENT_LIST_DIR}/../../../..")
set(BENCHMARK "${ROOT}/shared/benchmark")
set(PROTOCOL "${ROOT}/stations/production/firmware/main")

if(CONFIG_BENCHMARK_WIFI)
    set(NETWORK_SOURCES "network.c")
endif()
if(CONFIG_BENCHMARK_SERIAL)
    set(SERIAL_SOURCES "serial_frames.c" "serial_service.c")
endif()
if(CONFIG_BENCHMARK_TCP)
    list(APPEND NETWORK_SOURCES "tcp_frames.c" "tcp_service.c")
endif()
if(CONFIG_BENCHMARK_UDP)
    list(APPEND NETWORK_SOURCES "udp_service.c")
endif()
if(CONFIG_BENCHMARK_DIAGNOSTICS)
    list(APPEND NETWORK_SOURCES "diagnostics_service.c")
endif()
if(CONFIG_BENCHMARK_MQTT)
    list(APPEND NETWORK_SOURCES "mqtt_service.c")
endif()
if(CONFIG_BENCHMARK_MODBUS)
    list(APPEND NETWORK_SOURCES "modbus_registers.c" "modbus_service.c")
endif()

idf_component_register(
    SRCS "main.c" "responder.c" ${SERIAL_SOURCES}
         "${BENCHMARK}/atr.c" "${PROTOCOL}/protocol.c" ${NETWORK_SOURCES}
    INCLUDE_DIRS "." "${BENCHMARK}" "${PROTOCOL}"
    # ESP-IDF resolves component requirements before loading Kconfig.
    PRIV_REQUIRES esp_driver_uart esp_event esp_netif esp_wifi nvs_flash lwip esp_timer esp_hw_support
)
