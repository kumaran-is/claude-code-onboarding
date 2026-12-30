/* Level 1 host tests. Run: make iot-esp32-test (needs only a C compiler).
 * `--emit` prints encoded messages so the test script can check them against the shared JSON contract. */
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "telemetry.h"
#include "update_policy.h"

static int checks, failures;

#define CHECK(condition)                                                  \
    do {                                                                  \
        checks++;                                                         \
        if (!(condition)) {                                               \
            failures++;                                                   \
            fprintf(stderr, "FAIL %s:%d %s\n", __FILE__, __LINE__, #condition); \
        }                                                                 \
    } while (0)

static void readings(void)
{
    CHECK(reading_classify(true, 21.5, -40, 85).quality == QUALITY_OK);
    CHECK(reading_classify(true, 0.0, -40, 85).quality == QUALITY_OK); /* a real zero is a reading */
    CHECK(reading_classify(true, -40, -40, 85).quality == QUALITY_OK);
    CHECK(reading_classify(true, 85.01, -40, 85).quality == QUALITY_OUT_OF_RANGE);
    CHECK(reading_classify(false, 21.5, -40, 85).quality == QUALITY_MISSING);
    CHECK(reading_classify(true, NAN, -40, 85).quality == QUALITY_MISSING);
    CHECK(reading_classify(true, INFINITY, -40, 85).quality == QUALITY_MISSING);
}

static void outbox(void)
{
    outbox_t box;
    outbox_reset(&box);
    reading_t ok = reading_classify(true, 1, 0, 2);
    for (int i = 0; i < 3; i++) {
        outbox_add(&box, ok, (uint64_t)i);
    }
    CHECK(outbox_ack(&box, 1));
    CHECK(!outbox_ack(&box, 1)); /* a repeated ack changes nothing */
    CHECK(!outbox_ack(&box, 99));
    CHECK(box.count == 2 && outbox_peek(&box, 0)->seq == 0 && outbox_peek(&box, 1)->seq == 2);

    outbox_reset(&box);
    for (int i = 0; i < OUTBOX_CAPACITY + 3; i++) {
        outbox_add(&box, ok, (uint64_t)i);
    }
    CHECK(box.count == OUTBOX_CAPACITY && box.dropped == 3);
    CHECK(outbox_peek(&box, 0)->seq == 3); /* oldest dropped, sequence keeps the gap */
    CHECK(outbox_ack(&box, OUTBOX_CAPACITY + 2) && box.count == OUTBOX_CAPACITY - 1);
    CHECK(outbox_peek(&box, box.count) == NULL);
}

static void encoding(void)
{
    char out[TELEMETRY_JSON_MAX];
    sample_t sample = { .seq = 2, .uptime_ms = 1000, .reading = reading_classify(false, 0, 0, 1) };
    CHECK(telemetry_encode(out, sizeof(out), "dev-001", "boot-a", "temperature", "Cel", &sample) > 0);
    CHECK(strstr(out, "\"quality\":\"missing\",\"value\":null") != NULL);
    CHECK(telemetry_encode(out, 20, "dev-001", "boot-a", "temperature", "Cel", &sample) == 0);
    CHECK(telemetry_encode(out, sizeof(out), "Dev 1", "boot-a", "temperature", "Cel", &sample) == 0);
    CHECK(telemetry_encode(out, sizeof(out), "dev-001", "a\"b", "temperature", "Cel", &sample) == 0);
    CHECK(telemetry_encode(out, sizeof(out), "dev-001", "boot-a", "temperature\n", "Cel", &sample) == 0);
    CHECK(!telemetry_id_valid("") && !telemetry_id_valid(NULL));
}

static void acknowledgments(void)
{
    const char flat[] = "{\"boot_id\":\"b-1\",\"seq\":1,\"status\":\"stored\"}";
    CHECK(ack_payload_acceptable(flat, sizeof(flat) - 1));
    CHECK(!ack_payload_acceptable(flat, 0));
    CHECK(!ack_payload_acceptable(NULL, 4));
    CHECK(!ack_payload_acceptable("{\"a\":{\"b\":1}}", 13));
    CHECK(!ack_payload_acceptable("[[[[", 4));
    char big[ACK_MAX_BYTES + 1];
    memset(big, ' ', sizeof(big));
    CHECK(ack_payload_acceptable(big, ACK_MAX_BYTES));
    CHECK(!ack_payload_acceptable(big, ACK_MAX_BYTES + 1));
}

static void updates(void)
{
    update_device_t device = { .board = "esp32s3-devkit", .version = 5, .security_version = 2 };
    update_artifact_t good = { "esp32s3-devkit", 6, 2, true, true };
    update_artifact_t bad = good;
    CHECK(update_check(&device, &good) == UPDATE_ACCEPT);
    bad.complete = false;
    CHECK(update_check(&device, &bad) == UPDATE_INCOMPLETE);
    bad = good;
    bad.verified = false;
    CHECK(update_check(&device, &bad) == UPDATE_UNVERIFIED);
    bad = good;
    bad.board = "other-board";
    CHECK(update_check(&device, &bad) == UPDATE_WRONG_BOARD);
    bad = good;
    bad.security_version = 1;
    CHECK(update_check(&device, &bad) == UPDATE_ROLLBACK);
    bad = good;
    bad.version = 5;
    CHECK(update_check(&device, &bad) == UPDATE_NOT_NEWER);

    update_device_t unnamed = { .board = "", .version = 5, .security_version = 2 };
    bad = good;
    bad.board = "";
    CHECK(update_check(&unnamed, &bad) == UPDATE_WRONG_BOARD);

    CHECK(update_trial(true, true, 3, 3) == TRIAL_CONFIRM);   /* the last allowed boot */
    CHECK(update_trial(true, true, 4, 3) == TRIAL_ROLL_BACK); /* too late, even with passing diagnostics */
    CHECK(update_trial(false, false, 1, 3) == TRIAL_PENDING);
    CHECK(update_trial(true, true, 1, 3) == TRIAL_CONFIRM);
    CHECK(update_trial(true, false, 1, 3) == TRIAL_ROLL_BACK);
    CHECK(update_trial(false, false, 3, 3) == TRIAL_ROLL_BACK); /* never confirmed */
}

/* One message per quality, for the cross-language contract check. */
static void emit(void)
{
    const reading_t cases[] = { reading_classify(true, 21.5, -40, 85), reading_classify(false, 0, -40, 85),
                                reading_classify(true, 120.25, -40, 85), reading_classify(true, 0, -40, 85) };
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        char out[TELEMETRY_JSON_MAX];
        sample_t sample = { .seq = i, .uptime_ms = 1000 * i, .reading = cases[i] };
        if (telemetry_encode(out, sizeof(out), "dev-001", "boot-a", "temperature", "Cel", &sample)) {
            puts(out);
        }
    }
}

int main(int argc, char **argv)
{
    if (argc > 1 && strcmp(argv[1], "--emit") == 0) {
        emit();
        return 0;
    }
    readings();
    outbox();
    encoding();
    acknowledgments();
    updates();
    printf("host tests: %d checks, %d failed\n", checks, failures);
    return failures ? 1 : 0;
}
