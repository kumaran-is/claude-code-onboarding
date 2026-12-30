#include "telemetry.h"

#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

reading_t reading_classify(bool read_ok, double value, double min, double max)
{
    if (!read_ok || !isfinite(value)) {
        return (reading_t){ .quality = QUALITY_MISSING, .value = 0.0 };
    }
    quality_t quality = (value < min || value > max) ? QUALITY_OUT_OF_RANGE : QUALITY_OK;
    return (reading_t){ .quality = quality, .value = value };
}

bool ack_payload_acceptable(const char *data, size_t length)
{
    if (!data || length == 0 || length > ACK_MAX_BYTES) {
        return false;
    }
    size_t braces = 0;
    for (size_t i = 0; i < length; i++) {
        if (data[i] == '[' || (data[i] == '{' && ++braces > 1)) {
            return false;
        }
    }
    return true;
}

void outbox_reset(outbox_t *box)
{
    memset(box, 0, sizeof(*box));
}

void outbox_add(outbox_t *box, reading_t reading, uint64_t uptime_ms)
{
    if (box->count == OUTBOX_CAPACITY) {
        box->head = (box->head + 1) % OUTBOX_CAPACITY;
        box->count--;
        box->dropped++;
    }
    sample_t *slot = &box->items[(box->head + box->count) % OUTBOX_CAPACITY];
    *slot = (sample_t){ .seq = box->next_seq++, .uptime_ms = uptime_ms, .reading = reading };
    box->count++;
}

const sample_t *outbox_peek(const outbox_t *box, size_t i)
{
    return i < box->count ? &box->items[(box->head + i) % OUTBOX_CAPACITY] : NULL;
}

bool outbox_ack(outbox_t *box, uint64_t seq)
{
    for (size_t i = 0; i < box->count; i++) {
        if (outbox_peek(box, i)->seq != seq) {
            continue;
        }
        /* Close the gap by shifting the older samples up by one. */
        for (size_t j = i; j > 0; j--) {
            box->items[(box->head + j) % OUTBOX_CAPACITY] = box->items[(box->head + j - 1) % OUTBOX_CAPACITY];
        }
        box->head = (box->head + 1) % OUTBOX_CAPACITY;
        box->count--;
        return true;
    }
    return false;
}

static bool text_valid(const char *text, size_t max, const char *allowed)
{
    size_t length = text ? strlen(text) : 0;
    return length > 0 && length <= max && strspn(text, allowed) == length;
}

#define LOWER_DIGITS "abcdefghijklmnopqrstuvwxyz0123456789"

bool telemetry_id_valid(const char *id)
{
    return text_valid(id, TELEMETRY_ID_MAX, LOWER_DIGITS "-");
}

size_t telemetry_encode(char *out, size_t size, const char *device_id, const char *boot_id, const char *channel,
                        const char *unit, const sample_t *sample)
{
    static const char *const names[] = { "ok", "missing", "out_of_range" };
    /* Every string is checked against the contract's character set, so none needs JSON escaping. */
    if (!telemetry_id_valid(device_id) || !telemetry_id_valid(boot_id)
        || !text_valid(channel, 32, LOWER_DIGITS "_-")
        || !text_valid(unit, 16, LOWER_DIGITS "ABCDEFGHIJKLMNOPQRSTUVWXYZ_/%.-")) {
        return 0;
    }
    char value[32] = "null";
    if (sample->reading.quality != QUALITY_MISSING) {
        snprintf(value, sizeof(value), "%.9g", sample->reading.value);
    }
    /* observed_at stays null: this starter has no trusted wall clock. */
    int length = snprintf(out, size,
                          "{\"schema_version\":1,\"device_id\":\"%s\",\"boot_id\":\"%s\",\"seq\":%" PRIu64
                          ",\"channel\":\"%s\",\"quality\":\"%s\",\"value\":%s,\"unit\":\"%s\",\"uptime_ms\":%" PRIu64
                          ",\"observed_at\":null}",
                          device_id, boot_id, sample->seq, channel, names[sample->reading.quality], value, unit,
                          sample->uptime_ms);
    return (length > 0 && (size_t)length < size) ? (size_t)length : 0;
}
