#include "inspection_protocol.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include "sdkconfig.h"
#include <errno.h>
#include <fcntl.h>
#include <string.h>
#include <unistd.h>
#ifdef CONFIG_INSPECTION_BONUS
#include "bonus.h"
#include <netdb.h>
#endif

#define ROOT "mct431/inspection/v1/b/"
enum { LIMIT = 1536, WINDOW = 16, TX_CAP = 4096 };
typedef struct {
    int fd;
    uint8_t rx[LIMIT + 3], tx[TX_CAP];
    size_t received, used, sent;
    uint16_t next, pending[WINDOW];
    unsigned state;
    uint64_t activity;
    const char *root;
    unsigned handshake_ms;
} b_mqtt;

static size_t field(uint8_t *out, const char *str) {
    size_t n = strlen(str);
    out[0] = (uint8_t)(n >> 8); out[1] = (uint8_t)n;
    memcpy(out + 2, str, n);
    return n + 2;
}
static bool queue(b_mqtt *io, uint8_t head, const uint8_t *body, size_t size) {
    if (size > LIMIT || io->used + size + 3 > sizeof(io->tx)) return false;
    io->tx[io->used++] = head;
    io->tx[io->used++] = (uint8_t)((size & 127u) | (size >= 128 ? 128 : 0));
    if (size >= 128) io->tx[io->used++] = (uint8_t)(size >> 7);
    if (size) memcpy(io->tx + io->used, body, size);
    io->used += size;
    return true;
}
static size_t topic_field(uint8_t *out, const b_mqtt *io, const char *leaf) {
    char topic[128];
    size_t root = strlen(io->root), end = strlen(leaf);
    if (root + end >= sizeof(topic)) return 0;
    memcpy(topic, io->root, root); memcpy(topic + root, leaf, end + 1);
    return field(out, topic);
}
static bool publish_leaf(b_mqtt *io, const char *leaf, const uint8_t *body, size_t size);
static bool publish(const uint8_t *body, size_t size, void *context) {
    b_mqtt *io = context;
    if (io->state != 3 || size > S_PAYLOAD_MAX) return false;
    /* Shared encoder emits its envelope type immediately after v. */
    const char *leaf = "ack";
    char envelope[S_PAYLOAD_MAX + 1];
    memcpy(envelope, body, size);
    envelope[size] = 0;
    const char *type = strstr(envelope, "\"type\":");
    if (type && (!strncmp(type, "\"type\":\"HEARTBEAT\"", 18) || !strncmp(type, "\"type\":\"STATUS\"", 15)))
        leaf = "status";
    else if (type && (!strncmp(type, "\"type\":\"COMPLETED\"", 18) || !strncmp(type, "\"type\":\"REJECTED\"", 17)))
        leaf = "result";
    return publish_leaf(io, leaf, body, size);
}
static bool publish_leaf(b_mqtt *io, const char *leaf, const uint8_t *body, size_t size) {
    unsigned index = 0;
    while (index < WINDOW && io->pending[index]) ++index;
    if (index == WINDOW) return false;
    if (++io->next == 0) ++io->next;
    for (unsigned i = 0; i < WINDOW; ++i) if (io->pending[i] == io->next) return false;
    uint8_t wire[LIMIT];
    size_t offset = topic_field(wire, io, leaf);
    if (!offset) return false;
    wire[offset++] = (uint8_t)(io->next >> 8); wire[offset++] = (uint8_t)io->next;
#ifdef CONFIG_INSPECTION_BONUS
    size = b_seal(leaf, body, size, wire + offset, sizeof(wire) - offset);
    if (!size) return false;
#else
    memcpy(wire + offset, body, size);
#endif
    if (!queue(io, 0x32, wire, offset + size)) return false;
    io->pending[index] = io->next;
    return true;
}
#ifdef CONFIG_INSPECTION_BONUS
/* The gateway sends one job at a time. If it arrives while the sensor is
 * failed, keep it and inspect it after the repair instead of losing the part. */
static uint8_t held[S_PAYLOAD_MAX];
static size_t held_size;
#endif
static bool receive_packet(b_mqtt *io, s_protocol *protocol, unsigned header, const uint8_t *body, size_t size) {
    if (io->state == 1 && header == 0x20 && size == 2 && !body[0] && !body[1]) {
        uint8_t sub[140] = {0, 1};
        size_t n = 2 + topic_field(sub + 2, io, "request");
        sub[n++] = 1;
        io->state = 2;
        return queue(io, 0x82, sub, n);
    }
    if (io->state == 2 && header == 0x90 && size == 3 && !body[0] && body[1] == 1 && body[2] == 1) {
        io->state = 3; protocol->next_heartbeat = 0;
        return true;
    }
    if (io->state != 3) return false;
    if (header == 0xd0 && size == 0) return true;
    if (header == 0x40 && size == 2) {
        unsigned id = (unsigned)body[0] << 8 | body[1];
        for (unsigned i = 0; id && i < WINDOW; ++i) if (io->pending[i] == id) {
            io->pending[i] = 0;
            return true;
        }
        return false;
    }
    if ((header >> 4) != 3 || ((header >> 1) & 3) != 1 || size < 4) return false;
    size_t topic = (size_t)body[0] << 8 | body[1];
    if (topic + 4 > size || !(body[topic + 2] || body[topic + 3]) ||
        !queue(io, 0x40, body + topic + 2, 2)) return false;
    uint8_t expected[140];
    if (header & 1 || topic_field(expected, io, "request") != topic + 2 || memcmp(body, expected, topic + 2)) return true;
#ifdef CONFIG_INSPECTION_BONUS
    static uint8_t plain[LIMIT];
    uint64_t now = (uint64_t)esp_timer_get_time() / 1000;
    size_t length = b_open("request", body + topic + 4, size - topic - 4, plain, sizeof(plain));
    if (!length) return true; /* not produced with our key: ignore it */
    if (plain[0] != '{') return b_bonus_receive(plain, length, protocol, now);
    if (b_bonus_blocked()) {
        static const char job[] = "\"type\":\"INSPECT\"";
        for (size_t i = 0; length <= sizeof(held) && i + sizeof(job) - 1 <= length; ++i)
            if (!memcmp(plain + i, job, sizeof(job) - 1)) { memcpy(held, plain, length); held_size = length; break; }
        return true;
    }
    b_bonus_activity(now);
    return s_protocol_receive(plain, length, protocol);
#endif
    return s_protocol_receive(body + topic + 4, size - topic - 4, protocol);
}
static bool pump(b_mqtt *io, s_protocol *protocol, uint64_t now) {
    if (io->used > io->sent) {
        int n = send(io->fd, io->tx + io->sent, io->used - io->sent, 0);
        if (n > 0) {
            io->sent += (size_t)n;
            if (io->sent == io->used) io->sent = io->used = 0;
        } else if (!n || (errno != EAGAIN && errno != EWOULDBLOCK)) return false;
    }
    int n = recv(io->fd, io->rx + io->received, sizeof(io->rx) - io->received, 0);
    if (n > 0) {
        io->received += (size_t)n;
        io->activity = now;
    } else if (!n || (errno != EAGAIN && errno != EWOULDBLOCK)) return false;
    while (io->received >= 2) {
        size_t prefix = (io->rx[1] & 128) ? 3 : 2;
        if (io->received < prefix) break;
        size_t size = io->rx[1] & 127;
        if (prefix == 3) {
            if (!io->rx[2] || io->rx[2] & 128) return false;
            size += 128u * io->rx[2];
        }
        if (size > LIMIT) return false;
        if (io->received < prefix + size) break;
        if (!receive_packet(io, protocol, io->rx[0], io->rx + prefix, size)) return false;
        io->received -= prefix + size;
        memmove(io->rx, io->rx + prefix + size, io->received);
    }
    if (now - io->activity > (io->state == 3 ? 15000 : io->handshake_ms)) return false;
    return true;
}
static int connect_socket(const char *host, uint16_t port, unsigned wait_ms) {
    struct sockaddr_in peer = {.sin_family = AF_INET, .sin_port = htons(port)};
    if (inet_pton(AF_INET, host, &peer.sin_addr) != 1) {
#ifdef CONFIG_INSPECTION_BONUS /* the relay is addressed by name */
        struct addrinfo hints = {.ai_family = AF_INET, .ai_socktype = SOCK_STREAM}, *found = NULL;
        if (getaddrinfo(host, NULL, &hints, &found) || !found) return -1;
        peer.sin_addr = ((struct sockaddr_in *)found->ai_addr)->sin_addr;
        freeaddrinfo(found);
#else
        return -1;
#endif
    }
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    struct timeval timeout = {.tv_sec = wait_ms / 1000, .tv_usec = wait_ms % 1000 * 1000};
    fd_set writable;
    FD_ZERO(&writable); FD_SET(fd, &writable);
    int error = 0;
    socklen_t length = sizeof(error);
    if (fcntl(fd, F_SETFL, O_NONBLOCK) < 0 ||
        (connect(fd, (struct sockaddr *)&peer, sizeof(peer)) < 0 &&
         (errno != EINPROGRESS || select(fd + 1, NULL, &writable, NULL, &timeout) != 1 ||
          getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &length) < 0 || error))) {
        close(fd);
        return -1;
    }
    return fd;
}
static b_mqtt io;
#ifdef CONFIG_INSPECTION_BONUS
static bool send_status(const char *json, size_t size) {
    return io.state == 3 && publish_leaf(&io, "status", (const uint8_t *)json, size);
}
#endif
void b_mqtt_run(s_protocol *protocol, bool (*ready)(void)) {
    protocol->io = &io; protocol->send = publish;
    io.fd = -1;
    io.root = ROOT;
    uint64_t retry = 0, ping = 0;
    for (;;) {
        uint64_t now = (uint64_t)esp_timer_get_time() / 1000;
#ifdef CONFIG_INSPECTION_BONUS
        bool slept = b_bonus_tick(protocol, now, io.state == 3, send_status);
        now = (uint64_t)esp_timer_get_time() / 1000;
        if (slept && io.fd >= 0) { close(io.fd); io.fd = -1; io.state = 0; }
        b_endpoint to = b_bonus_endpoint();
        /* A failed sensor finishes its current job, then reports no heartbeat. */
        if (protocol->app.active || !b_bonus_blocked())
#else
        struct { const char *host, *user, *password, *root; uint16_t port; bool relay; } to = {
            CONFIG_INSPECTION_MQTT_HOST, CONFIG_INSPECTION_MQTT_USER, CONFIG_INSPECTION_MQTT_PASSWORD,
            ROOT, CONFIG_INSPECTION_MQTT_PORT, false};
#endif
        s_protocol_tick(protocol, now);
#ifdef CONFIG_INSPECTION_BONUS
        if (held_size && !b_bonus_blocked()) {
            (void)s_protocol_receive(held, held_size, protocol);
            held_size = 0;
        }
#endif
        if (io.fd >= 0 && (!ready() || !pump(&io, protocol, now))) {
            close(io.fd); io.fd = -1; io.state = 0;
        }
        if (io.state == 3 && now >= ping) {
            if (queue(&io, 0xc0, NULL, 0)) ping = now + 5000;
        }
        /* Only the relay, which sees nothing but encrypted payloads, may be anonymous. */
        bool login = to.user[0] && to.password[0];
        if (io.fd < 0 && ready() && now >= retry && to.host[0] && (login || to.relay) &&
            strlen(to.user) + strlen(to.password) < 510) {
            int fd = connect_socket(to.host, to.port, to.relay ? 4000 : 100);
            now = (uint64_t)esp_timer_get_time() / 1000;
            retry = now + (to.relay ? 2000 : 500);
            if (fd >= 0) {
                memset(&io, 0, sizeof(io));
                io.fd = fd; io.state = 1; io.next = 1; io.activity = now; ping = now + 5000;
                io.root = to.root; io.handshake_ms = to.relay ? 6000 : 1500;
                uint8_t body[760] = {0, 4, 'M', 'Q', 'T', 'T', 4, login ? 0xc2 : 2, 0, 30};
                size_t n = 10 + (to.relay ? topic_field(body + 10, &io, "station") : field(body + 10, "mct431-esp32-b"));
                if (login) { n += field(body + n, to.user); n += field(body + n, to.password); }
                (void)queue(&io, 0x10, body, n);
            }
        }
        vTaskDelay(1);
    }
}
