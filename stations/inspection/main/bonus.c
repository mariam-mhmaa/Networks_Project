#include "bonus.h"
#include "driver/gpio.h"
#include "esp_app_desc.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_random.h"
#include "esp_sleep.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "psa/crypto.h"
#include "sdkconfig.h"
#include <stdio.h>
#include <string.h>

static const char *TAG = "bonus";
typedef enum { AWAKE, INACTIVITY, NETWORK_LOST, SENSOR_FAILURE, UPDATE } b_reason;
static const char *const reasons[] = {"power_on", "inactivity", "network_lost", "sensor_failure", "update"};

/* RTC memory survives deep sleep (and nothing else does). */
static RTC_DATA_ATTR uint32_t sleep_count, offline_sleeps;
static RTC_DATA_ATTR uint8_t last_reason, network;
static RTC_DATA_ATTR bool injected_fault;
/* Not initialised at a software restart either: marks the restart into new firmware. */
static RTC_NOINIT_ATTR uint32_t update_mark;
#define UPDATE_MARK 0x55504400u

static char boot[S_BOOT_SIZE];
static psa_key_id_t key;
static uint32_t last_seq;
static uint64_t activity, offline_since, fault_since, online_since, next_status, rest_at, restart_at;
static uint32_t idle_limit_ms;
static b_reason rest_reason;
static uint32_t rest_ms;
static bool verified;

/* ---- Two hotspots ------------------------------------------------------ */
static volatile bool wifi_wanted, wifi_up;
static volatile uint64_t wifi_next;
static volatile unsigned wifi_attempts;

static uint64_t ms(void) { return (uint64_t)(esp_timer_get_time() / 1000); }

static bool second_network(void) { return CONFIG_INSPECTION_WIFI2_SSID[0] != 0; }

void b_bonus_wifi_event(bool started, bool connected) {
    wifi_up = connected;
    if (connected) { wifi_attempts = 0; return; }
    /* Back off 0.5, 1, 2, 4, 8 s instead of flooding the hotspot. */
    unsigned step = wifi_attempts / 2 < 4 ? wifi_attempts / 2 : 4;
    wifi_next = started ? 0 : ms() + (500u << step);
    wifi_wanted = true;
}

static void wifi_tick(uint64_t now) {
    if (!wifi_wanted || now < wifi_next) return;
    wifi_wanted = false;
    if (wifi_attempts && second_network()) network ^= 1;
    wifi_config_t config = {.sta.threshold.authmode = WIFI_AUTH_WPA2_PSK};
    strlcpy((char *)config.sta.ssid, network ? CONFIG_INSPECTION_WIFI2_SSID : CONFIG_INSPECTION_WIFI_SSID,
            sizeof(config.sta.ssid));
    strlcpy((char *)config.sta.password, network ? CONFIG_INSPECTION_WIFI2_PASSWORD : CONFIG_INSPECTION_WIFI_PASSWORD,
            sizeof(config.sta.password));
    ++wifi_attempts;
    ESP_LOGI(TAG, "joining hotspot %c (attempt %u)", network ? 'B' : 'A', wifi_attempts);
    if (esp_wifi_set_config(WIFI_IF_STA, &config) != ESP_OK || esp_wifi_connect() != ESP_OK)
        b_bonus_wifi_event(false, false);
}

b_endpoint b_bonus_endpoint(void) {
    if (network) return (b_endpoint){CONFIG_INSPECTION_RELAY_HOST, "", "", CONFIG_INSPECTION_RELAY_ROOT,
                                     CONFIG_INSPECTION_RELAY_PORT, true};
    return (b_endpoint){CONFIG_INSPECTION_MQTT_HOST, CONFIG_INSPECTION_MQTT_USER, CONFIG_INSPECTION_MQTT_PASSWORD,
                        "mct431/inspection/v1/b/", CONFIG_INSPECTION_MQTT_PORT, false};
}

/* ---- AES-256-GCM: nonce | ciphertext | tag ------------------------------ */
size_t b_seal(const char *leaf, const uint8_t *plain, size_t size, uint8_t *out, size_t capacity) {
    size_t written = 0;
    if (capacity < size + B_SEAL_OVERHEAD) return 0;
    esp_fill_random(out, 12);
    return psa_aead_encrypt(key, PSA_ALG_GCM, out, 12, (const uint8_t *)leaf, strlen(leaf), plain, size,
                            out + 12, capacity - 12, &written) == PSA_SUCCESS ? written + 12 : 0;
}

size_t b_open(const char *leaf, const uint8_t *sealed, size_t size, uint8_t *out, size_t capacity) {
    size_t written = 0;
    if (size <= B_SEAL_OVERHEAD) return 0;
    return psa_aead_decrypt(key, PSA_ALG_GCM, sealed, 12, (const uint8_t *)leaf, strlen(leaf), sealed + 12,
                            size - 12, out, capacity, &written) == PSA_SUCCESS ? written : 0;
}

static int nibble(char c) {
    return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
}

static void load_key(void) {
    static const char hex[] = CONFIG_INSPECTION_PAYLOAD_KEY;
    uint8_t raw[32];
    bool ok = strlen(hex) == 64;
    for (unsigned i = 0; ok && i < 32; ++i) {
        int high = nibble(hex[2 * i]), low = nibble(hex[2 * i + 1]);
        ok = high >= 0 && low >= 0;
        raw[i] = (uint8_t)(high << 4 | low);
    }
    psa_key_attributes_t attributes = PSA_KEY_ATTRIBUTES_INIT;
    psa_set_key_usage_flags(&attributes, PSA_KEY_USAGE_ENCRYPT | PSA_KEY_USAGE_DECRYPT);
    psa_set_key_algorithm(&attributes, PSA_ALG_GCM);
    psa_set_key_type(&attributes, PSA_KEY_TYPE_AES);
    psa_set_key_bits(&attributes, 256);
    /* Never fall back to plain text. */
    if (!ok || psa_crypto_init() != PSA_SUCCESS || psa_import_key(&attributes, raw, sizeof(raw), &key) != PSA_SUCCESS) {
        ESP_LOGE(TAG, "Set a 64-digit lowercase hexadecimal payload key");
        abort();
    }
    memset(raw, 0, sizeof(raw));
}

/* ---- OTA over the same encrypted channel -------------------------------- */
static struct {
    const esp_partition_t *slot;
    esp_ota_handle_t handle;
    uint32_t size, offset;
    uint64_t touched;
    bool active, reply;
    const char *state;
} ota = {.state = "none"};

static uint32_t be32(const uint8_t *p) {
    return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

static void ota_fail(const char *why) {
    if (ota.active) (void)esp_ota_abort(ota.handle);
    ota.active = false;
    ota.state = why;
    ESP_LOGW(TAG, "update refused/stopped: %s", why);
}

static void ota_begin(const uint8_t *body, size_t size, const s_protocol *protocol) {
    if (ota.active) ota_fail("restarted");
    ota.offset = 0;
    if (protocol->app.active || protocol->app.run_open) { ota_fail("batch_open"); return; }
    if (size != 4) { ota_fail("bad_request"); return; }
    ota.size = be32(body);
    ota.slot = esp_ota_get_next_update_partition(NULL);
    if (!ota.slot || !ota.size || ota.size > ota.slot->size) { ota_fail("wrong_size"); return; }
    if (esp_ota_begin(ota.slot, OTA_WITH_SEQUENTIAL_WRITES, &ota.handle) != ESP_OK) { ota_fail("begin_failed"); return; }
    ota.active = true;
    ota.state = "receiving";
}

static void ota_data(const uint8_t *body, size_t size) {
    if (!ota.active || size < 5 || be32(body) != ota.offset) return; /* the reply repeats the wanted offset */
    body += 4; size -= 4;
    if (!ota.offset) {
        /* The first piece carries the application name: refuse other boards' images. */
        const size_t at = sizeof(esp_image_header_t) + sizeof(esp_image_segment_header_t);
        esp_app_desc_t next;
        if (size < at + sizeof(next)) { ota_fail("bad_image"); return; }
        memcpy(&next, body + at, sizeof(next));
        if (next.magic_word != ESP_APP_DESC_MAGIC_WORD ||
            strncmp(next.project_name, esp_app_get_description()->project_name, sizeof(next.project_name))) {
            ota_fail("wrong_firmware"); return;
        }
    }
    if (size > ota.size - ota.offset || esp_ota_write(ota.handle, body, size) != ESP_OK) { ota_fail("write_failed"); return; }
    ota.offset += (uint32_t)size;
}

static void ota_end(uint64_t now) {
    if (!ota.active) return;
    if (ota.offset != ota.size) { ota_fail("incomplete"); return; }
    ota.active = false;
    /* esp_ota_end checks the image structure and its SHA-256. */
    if (esp_ota_end(ota.handle) != ESP_OK || esp_ota_set_boot_partition(ota.slot) != ESP_OK) { ota_fail("bad_image"); return; }
    ota.state = "installed";
    restart_at = now + 1500;
}

/* ---- Commands: type | boot id | rising number | details ----------------- */
bool b_bonus_receive(const uint8_t *body, size_t size, s_protocol *protocol, uint64_t now) {
    if (size < 38 || memcmp(body + 1, boot, 32) || be32(body + 33) <= last_seq) return true; /* old or replayed */
    last_seq = be32(body + 33);
    const uint8_t kind = body[0], action = body[37];
    body += 38; size -= 38;
    if (kind == 'C') {
        b_bonus_activity(now);
        if (action == 'F') injected_fault = true;
        else if (action == 'R') injected_fault = false;
        else if (action == 'S' && !protocol->app.run_open && !ota.active) activity = 0, idle_limit_ms = 0;
        next_status = 0;
    } else if (kind == 'O') {
        b_bonus_activity(now);
        ota.touched = now;
        ota.reply = true;
        if (action == 'B') ota_begin(body, size, protocol);
        else if (action == 'D') ota_data(body, size);
        else if (action == 'E') ota_end(now);
    }
    return true;
}

/* ---- Sleep -------------------------------------------------------------- */
static bool sensor_failed(void) {
    return injected_fault || !gpio_get_level(CONFIG_INSPECTION_SENSOR_GPIO);
}
bool b_bonus_blocked(void) { return sensor_failed(); }

void b_bonus_activity(uint64_t now) {
    activity = now;
    idle_limit_ms = CONFIG_INSPECTION_IDLE_SECONDS * 1000u;
}

void b_bonus_init(const char *boot_id) {
    strlcpy(boot, boot_id, sizeof(boot));
    if (esp_reset_reason() != ESP_RST_DEEPSLEEP) {
        bool updated = esp_reset_reason() == ESP_RST_SW && (update_mark & ~1u) == UPDATE_MARK;
        last_reason = updated ? UPDATE : AWAKE;
        network = updated ? update_mark & 1u : 0; /* the rest of RTC memory restarts at zero */
    }
    update_mark = 0;
    if (!second_network()) network = 0;
    load_key();
    const gpio_config_t sensor = {.pin_bit_mask = 1ull << CONFIG_INSPECTION_SENSOR_GPIO,
                                  .mode = GPIO_MODE_INPUT, .pull_up_en = GPIO_PULLUP_ENABLE};
    ESP_ERROR_CHECK(gpio_config(&sensor));
    b_bonus_activity(ms());
    /* Woken from an inactivity sleep: listen briefly, then rest again. */
    if (last_reason == INACTIVITY) idle_limit_ms = 15000;
    offline_since = ms();
    ESP_LOGI(TAG, "firmware %s from %s; started after %s; %u sleeps", esp_app_get_description()->version,
             esp_ota_get_running_partition()->label, reasons[last_reason], (unsigned)sleep_count);
}

static void status(b_status_fn send, uint64_t now, const char *state) {
    char text[640];
    wifi_ap_record_t ap = {0};
    (void)esp_wifi_sta_get_ap_info(&ap);
    uint64_t used = now - activity;
    int n = snprintf(text, sizeof(text),
        "{\"v\":1,\"type\":\"DEVICE\",\"boot_id\":\"%s\",\"uptime_ms\":%llu,\"state\":\"%s\",\"reason\":\"%s\","
        "\"sleep_ms\":%u,\"idle_in_ms\":%u,\"started_after\":\"%s\",\"sleeps\":%u,\"sensor\":\"%s\","
        "\"network\":\"%c\",\"rssi\":%d,\"firmware\":\"%s\",\"slot\":\"%s\",\"confirmed\":%s,"
        "\"update\":\"%s\",\"update_offset\":%u}",
        boot, (unsigned long long)now, state, reasons[rest_at ? rest_reason : AWAKE], rest_at ? (unsigned)rest_ms : 0u,
        used < idle_limit_ms ? (unsigned)(idle_limit_ms - used) : 0u, reasons[last_reason], (unsigned)sleep_count,
        sensor_failed() ? "failed" : "ok", network ? 'B' : 'A', ap.rssi, esp_app_get_description()->version,
        esp_ota_get_running_partition()->label, verified ? "true" : "false", ota.state, (unsigned)ota.offset);
    if (n > 0 && (size_t)n < sizeof(text) && send(text, (size_t)n)) next_status = now + 2000;
}

static bool rest(s_protocol *protocol, uint64_t now) {
    esp_ota_img_states_t image;
    if (esp_ota_get_state_partition(esp_ota_get_running_partition(), &image) == ESP_OK &&
        image == ESP_OTA_IMG_PENDING_VERIFY && rest_reason == NETWORK_LOST) {
        ESP_LOGE(TAG, "new firmware cannot reach the gateway; returning to the previous one");
        esp_ota_mark_app_invalid_rollback_and_reboot();
    }
    ++sleep_count;
    if (rest_reason == NETWORK_LOST && second_network()) network ^= 1; /* start with the other hotspot */
    ESP_LOGW(TAG, "%s sleep for %u ms: %s", protocol->app.run_open ? "light" : "deep", (unsigned)rest_ms, reasons[rest_reason]);
    esp_sleep_enable_timer_wakeup((uint64_t)rest_ms * 1000);
    (void)esp_wifi_stop();
    if (!protocol->app.run_open) {
        last_reason = rest_reason;
        esp_deep_sleep_start();
    }
    /* A batch is open: its results live in RAM, so use light sleep, which keeps it. */
    (void)esp_light_sleep_start();
    rest_at = 0;
    now = ms();
    offline_since = now;
    fault_since = online_since = 0;
    wifi_attempts = 0;
    b_bonus_activity(now);
    (void)esp_wifi_start();
    return true;
}

static void plan(b_reason reason, uint32_t duration, uint64_t now) {
    rest_reason = reason;
    rest_ms = duration;
    rest_at = now + 600; /* time to announce it */
    next_status = 0;
}

bool b_bonus_tick(s_protocol *protocol, uint64_t now, bool online, b_status_fn send) {
    wifi_tick(now);
    bool failed = sensor_failed();
    if (online) {
        offline_since = now;
        offline_sleeps = 0;
        if (!online_since) { online_since = now; next_status = 0; }
        if (!verified) { /* a new image is kept only after it reaches the gateway's broker */
            (void)esp_ota_mark_app_valid_cancel_rollback();
            verified = true;
        }
    } else online_since = 0;
    if (!failed) fault_since = 0;
    else if (!fault_since) { fault_since = now; next_status = 0; }

    if (ota.active && now - ota.touched > 20000) { ota_fail("timed_out"); next_status = 0; }
    if (restart_at && now >= restart_at) { update_mark = UPDATE_MARK | network; esp_restart(); }

    if (online && (ota.reply || now >= next_status)) {
        ota.reply = false;
        status(send, now, rest_at ? "sleeping" : failed ? "sensor_failed" : ota.active ? "updating" : "awake");
    }
    if (protocol->app.active || ota.active || restart_at) { rest_at = 0; return false; }
    if (rest_at && rest_reason == INACTIVITY && (protocol->app.run_open || now - activity < 600)) rest_at = 0; /* new work won */
    if (rest_at) return now >= rest_at && rest(protocol, now);

    if (failed && ((online_since && now - online_since > 6000 && now - fault_since > 1000) || now - fault_since > 25000))
        plan(SENSOR_FAILURE, 10000, now);
    else if (now - offline_since > 30000) {
        plan(NETWORK_LOST, 10000u << (offline_sleeps < 3 ? offline_sleeps : 3), now);
        ++offline_sleeps;
    } else if (online && !failed && !protocol->app.run_open && now - activity > idle_limit_ms)
        plan(INACTIVITY, CONFIG_INSPECTION_SLEEP_SECONDS * 1000u, now);
    return false;
}
