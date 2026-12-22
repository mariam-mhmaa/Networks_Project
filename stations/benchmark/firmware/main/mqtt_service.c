#include "network.h"
#include "responder.h"

#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#include "esp_random.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include "sdkconfig.h"

#define MQTT_LIMIT 512
#define MQTT_WINDOW 32
#define ROOT "mct431/bench/v1/" CONFIG_BENCHMARK_MQTT_DEVICE "/"

typedef struct {
    int fd;
    uint16_t next_id;
    uint16_t pending[MQTT_WINDOW];
    unsigned qos;
    char topic[120];
} mqtt_client;

static benchmark_counts counts;
static uint32_t boot_id;

const benchmark_counts *benchmark_mqtt_counts(void)
{
    return &counts;
}

static bool exchange_bytes(int fd, uint8_t *bytes, size_t size, bool write)
{
    while (size) {
        int n = write ? send(fd, bytes, size, 0) : recv(fd, bytes, size, 0);
        if (n <= 0) return false;
        bytes += n;
        size -= (size_t)n;
    }
    return true;
}

static bool send_packet(int fd, uint8_t header, uint8_t *body, size_t size)
{
    uint8_t prefix[3] = {header, (uint8_t)(size % 128), (uint8_t)(size / 128)};
    if (size >= 128) prefix[1] |= 128;
    return size <= MQTT_LIMIT && exchange_bytes(fd, prefix, size >= 128 ? 3 : 2, true) &&
           exchange_bytes(fd, body, size, true);
}

static bool read_packet(int fd, uint8_t *header, uint8_t *body, size_t *size)
{
    uint8_t prefix[2];
    if (!exchange_bytes(fd, prefix, 2, false)) return false;
    *header = prefix[0];
    *size = prefix[1] & 127;
    if (prefix[1] & 128) {
        uint8_t high;
        if (!exchange_bytes(fd, &high, 1, false) || !high || high > 4) return false;
        *size += 128u * high;
    }
    return *size <= MQTT_LIMIT && exchange_bytes(fd, body, *size, false);
}

static size_t string_field(uint8_t *body, const char *value)
{
    size_t len = strlen(value);
    body[0] = (uint8_t)(len >> 8);
    body[1] = (uint8_t)len;
    memcpy(body + 2, value, len);
    return len + 2;
}

static bool start_session(mqtt_client *client)
{
    static const char user[] = CONFIG_BENCHMARK_MQTT_USER;
    static const char password[] = CONFIG_BENCHMARK_MQTT_PASSWORD;
    uint8_t body[MQTT_LIMIT] = {0, 4, 'M', 'Q', 'T', 'T', 4, 2, 0, 30};
    char name[24];
    (void)snprintf(name, sizeof(name), "mcta%08" PRIx32, boot_id);
    size_t length = 10 + string_field(body + 10, name);
    if (sizeof(user) + sizeof(password) + length + 4 > sizeof(body) || (password[0] && !user[0])) return false;
    if (user[0]) {
        body[7] |= 128;
        length += string_field(body + length, user);
    }
    if (password[0]) {
        body[7] |= 64;
        length += string_field(body + length, password);
    }
    uint8_t header;
    if (!send_packet(client->fd, 0x10, body, length) ||
        !read_packet(client->fd, &header, body, &length) ||
        header != 0x20 || length != 2 || body[0] || body[1]) return false;
    body[0] = 0;
    body[1] = 1;
    length = 2 + string_field(body + 2, ROOT "+/+/request");
    body[length++] = 1;
    length += string_field(body + length, ROOT "+/+/probe");
    body[length++] = 0;
    return send_packet(client->fd, 0x82, body, length) &&
           read_packet(client->fd, &header, body, &length) &&
           header == 0x90 && length == 4 && !body[0] && body[1] == 1 && body[2] == 1 && !body[3];
}

static bool publish(mqtt_client *client, const char *leaf, const uint8_t *data, size_t size, unsigned qos)
{
    uint8_t body[MQTT_LIMIT];
    char topic[140];
    int written = snprintf(topic, sizeof(topic), "%s/%s", client->topic, leaf);
    if (written < 0 || (size_t)written >= sizeof(topic) || size + (size_t)written + 4 > sizeof(body)) return false;
    size_t length = string_field(body, topic);
    if (qos) {
        size_t index;
        for (index = 0; index < MQTT_WINDOW && client->pending[index]; ++index) {}
        if (index == MQTT_WINDOW) return false;
        if (++client->next_id == 0) ++client->next_id;
        for (size_t i = 0; i < MQTT_WINDOW; ++i) {
            if (client->pending[i] == client->next_id) return false;
        }
        client->pending[index] = client->next_id;
        body[length++] = (uint8_t)(client->next_id >> 8);
        body[length++] = (uint8_t)client->next_id;
    }
    memcpy(body + length, data, size);
    return send_packet(client->fd, (uint8_t)(0x30 | qos << 1), body, length + size);
}

static bool echo(const uint8_t *bytes, size_t size, void *context)
{
    mqtt_client *client = context;
    return publish(client, "response", bytes, size, client->qos);
}

static bool diagnostic(mqtt_client *client, const char *kind)
{
    char data[112];
    int size = snprintf(data, sizeof(data), "%s boot=%08" PRIx32 " valid=%" PRIu32 " invalid=%" PRIu32
                        " framing=%" PRIu32 " tx_errors=%" PRIu32,
                        kind, boot_id, counts.valid_records, counts.invalid_records,
                        counts.framing_errors, counts.tx_errors);
    return size > 0 && (size_t)size < sizeof(data) &&
           publish(client, "diagnostic", (const uint8_t *)data, (size_t)size, 0);
}

static bool receive_publish(mqtt_client *client, uint8_t header, uint8_t *body, size_t size)
{
    if (size < 2) return false;
    unsigned qos = (header >> 1) & 3;
    size_t length = ((size_t)body[0] << 8) | body[1];
    size_t offset = 2 + length;
    if (!length || qos > 1 || offset + qos * 2 > size) return false;
    if (qos) {
        if (!(body[offset] || body[offset + 1]) ||
            !send_packet(client->fd, 0x40, body + offset, 2)) return false;
    }
    if ((header & 1) || length >= sizeof(client->topic) || length <= sizeof(ROOT) ||
        memcmp(body + 2, ROOT, sizeof(ROOT) - 1) || memchr(body + 2, 0, length)) return true;
    memcpy(client->topic, body + 2, length);
    client->topic[length] = 0;
    char *leaf = strrchr(client->topic, '/');
    const char *path = client->topic + sizeof(ROOT) - 1;
    if ((strncmp(path, "q0/", 3) && strncmp(path, "q1/", 3)) ||
        leaf - path != 27 || strspn(path + 3, "0123456789abcdef") != 24) return true;
    bool probe = strcmp(leaf, "/probe") == 0;
    if (!probe && strcmp(leaf, "/request")) return true;
    *leaf = 0;
    client->qos = (unsigned)(path[1] - '0');
    if (probe) return diagnostic(client, "ready");
    if (qos != client->qos) return true;
    offset += qos * 2;
    uint32_t invalid = counts.invalid_records;
    if (!benchmark_respond(&counts, body + offset, size - offset, echo, client)) return false;
    return counts.invalid_records == invalid || diagnostic(client, "rejected_atr");
}

static bool dispatch(mqtt_client *client, uint8_t header, uint8_t *body, size_t size)
{
    if (header >> 4 == 3) return receive_publish(client, header, body, size);
    if (header == 0xd0 && size == 0) return true;
    if (header != 0x40 || size != 2) return false;
    uint16_t id = (uint16_t)((unsigned)body[0] << 8 | body[1]);
    for (size_t i = 0; id && i < MQTT_WINDOW; ++i) {
        if (client->pending[i] == id) {
            client->pending[i] = 0;
            return true;
        }
    }
    return false;
}

static int open_broker(void)
{
    struct sockaddr_in peer = {.sin_family = AF_INET, .sin_port = htons(CONFIG_BENCHMARK_MQTT_PORT)};
    if (inet_pton(AF_INET, CONFIG_BENCHMARK_MQTT_HOST, &peer.sin_addr) != 1) return -1;
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    int error = 0;
    socklen_t length = sizeof(error);
    struct timeval timeout = {.tv_sec = 1};
    if (fcntl(fd, F_SETFL, O_NONBLOCK) < 0 ||
        (connect(fd, (struct sockaddr *)&peer, sizeof(peer)) < 0 &&
         (errno != EINPROGRESS || benchmark_socket_wait(fd, true, 1500) != 1 ||
          getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &length) < 0 || error)) ||
        fcntl(fd, F_SETFL, 0) < 0 ||
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout)) < 0 ||
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)) < 0) {
        close(fd);
        return -1;
    }
    return fd;
}

void benchmark_mqtt_task(void *context)
{
    (void)context;
    static const char device[] = CONFIG_BENCHMARK_MQTT_DEVICE;
    if (sizeof(device) < 2 || sizeof(device) > 25 ||
        strspn(device, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-") != sizeof(device) - 1) {
        vTaskDelete(NULL);
        return;
    }
    boot_id = benchmark_boot_identity();
    for (;;) {
        if (benchmark_network_ready()) {
            unsigned generation = benchmark_network_generation();
            mqtt_client client = {.fd = open_broker(), .next_id = 1};
            if (client.fd >= 0) {
                if (start_session(&client)) {
                    unsigned idle = 0;
                    while (benchmark_network_ready() && generation == benchmark_network_generation()) {
                        int available = benchmark_socket_wait(client.fd, false, 250);
                        if (available < 0) break;
                        if (!available) {
                            if (++idle == 40 && !send_packet(client.fd, 0xc0, NULL, 0)) break;
                            if (idle == 56) break;
                            continue;
                        }
                        uint8_t header, body[MQTT_LIMIT];
                        size_t size;
                        if (!read_packet(client.fd, &header, body, &size) ||
                            !dispatch(&client, header, body, size)) break;
                        idle = 0;
                    }
                }
                close(client.fd);
            }
        }
        vTaskDelay(pdMS_TO_TICKS(500));
    }
}
