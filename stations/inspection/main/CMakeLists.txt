set(ALTERNATIVE_SOURCES "")
if(CONFIG_INSPECTION_CARRIER_MQTT)
    list(APPEND ALTERNATIVE_SOURCES "mqtt_service.c")
    if(CONFIG_INSPECTION_BONUS)
        list(APPEND ALTERNATIVE_SOURCES "bonus.c")
    endif()
elseif(CONFIG_INSPECTION_CARRIER_MODBUS)
    list(APPEND ALTERNATIVE_SOURCES "mailbox.c" "modbus_service.c")
endif()
idf_component_register(SRCS "main.c" "tcp_frames.c" "tcp_service.c" ${ALTERNATIVE_SOURCES}
                         "inspection_app.c" "inspection_protocol.c" "vendor/cjson/cJSON.c"
                    PRIV_REQUIRES esp_wifi esp_event esp_netif nvs_flash lwip freertos esp_timer mbedtls app_update esp_app_format esp_driver_gpio bootloader_support
                    INCLUDE_DIRS ".")
target_compile_definitions(${COMPONENT_LIB} PRIVATE CJSON_NESTING_LIMIT=8 CJSON_HIDE_SYMBOLS)
