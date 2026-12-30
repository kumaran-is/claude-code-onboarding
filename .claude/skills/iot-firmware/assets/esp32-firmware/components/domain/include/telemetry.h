/* Portable telemetry logic: no ESP-IDF or FreeRTOS headers, so it runs in host tests. */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define TELEMETRY_ID_MAX 64
#define TELEMETRY_JSON_MAX 512
#define OUTBOX_CAPACITY 16

typedef enum { QUALITY_OK, QUALITY_MISSING, QUALITY_OUT_OF_RANGE } quality_t;

typedef struct {
    quality_t quality;
    double value; /* meaningful unless quality is QUALITY_MISSING */
} reading_t;

/* A failed or non-finite read is missing, never zero. Limits are inclusive. */
reading_t reading_classify(bool read_ok, double value, double min, double max);

typedef struct {
    uint64_t seq;
    uint64_t uptime_ms;
    reading_t reading;
} sample_t;

/* Unacknowledged samples, oldest first. When full the oldest is dropped and counted: the gap stays visible. */
typedef struct {
    sample_t items[OUTBOX_CAPACITY];
    size_t head;
    size_t count;
    uint32_t dropped;
    uint64_t next_seq;
} outbox_t;

/* An acknowledgment is one small flat object. Check this BEFORE parsing: a recursive parser given deeply nested
 * input overflows a task stack. The payload need not be NUL-terminated. */
#define ACK_MAX_BYTES 256
bool ack_payload_acceptable(const char *data, size_t length);

/* Not named outbox_init: the ESP-MQTT component already exports that symbol. */
void outbox_reset(outbox_t *box);
void outbox_add(outbox_t *box, reading_t reading, uint64_t uptime_ms);
/* The i-th pending sample (0 = oldest), or NULL. */
const sample_t *outbox_peek(const outbox_t *box, size_t i);
/* Removes the sample the gateway acknowledged. False when it is not pending. */
bool outbox_ack(outbox_t *box, uint64_t seq);

/* True for 1..64 characters of a-z, 0-9 and '-', as the contract requires. */
bool telemetry_id_valid(const char *id);

/* Writes one contract v1 message. Returns its length, or 0 when an id is invalid or out is too small. */
size_t telemetry_encode(char *out, size_t size, const char *device_id, const char *boot_id, const char *channel,
                        const char *unit, const sample_t *sample);
