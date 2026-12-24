/* Bonus features for ESP32 B: encrypted payloads, sleep, OTA, second hotspot.
 * Built only with CONFIG_INSPECTION_BONUS; the accepted firmware is unchanged. */
#pragma once
#include "inspection_protocol.h"

#define B_SEAL_OVERHEAD 28u /* 12-byte nonce + 16-byte authentication tag */
typedef struct { const char *host, *user, *password, *root; uint16_t port; bool relay; } b_endpoint;
typedef bool (*b_status_fn)(const char *json, size_t length);

void b_bonus_init(const char *boot_id);
/* Wi-Fi events only record facts; b_bonus_tick() owns reconnection and sleep. */
void b_bonus_wifi_event(bool started, bool connected);
b_endpoint b_bonus_endpoint(void);
/* AES-256-GCM. leaf ("request", "status", ...) is authenticated with the data. */
size_t b_seal(const char *leaf, const uint8_t *plain, size_t size, uint8_t *out, size_t capacity);
size_t b_open(const char *leaf, const uint8_t *sealed, size_t size, uint8_t *out, size_t capacity);
/* A decrypted request that is not JSON: a control command or an OTA piece. */
bool b_bonus_receive(const uint8_t *body, size_t size, s_protocol *protocol, uint64_t now);
void b_bonus_activity(uint64_t now);
bool b_bonus_blocked(void); /* failed sensor: accept no inspection work */
/* Returns true when it slept in place, so the MQTT connection must be reopened. */
bool b_bonus_tick(s_protocol *protocol, uint64_t now, bool online, b_status_fn send);
