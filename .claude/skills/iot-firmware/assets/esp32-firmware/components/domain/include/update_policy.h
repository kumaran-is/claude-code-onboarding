/* Update eligibility and trial-boot decisions, portable so every rejection path has a host test.
 *
 * This is policy only. Signature and image verification belong to the platform (secure boot, esp_https_ota);
 * the caller passes their result in `verified`. It does not download or write anything.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    const char *board;
    uint32_t version;          /* monotonic build number */
    uint32_t security_version; /* anti-rollback floor */
    bool verified;             /* platform signature and digest check passed */
    bool complete;             /* every byte received */
} update_artifact_t;

typedef struct {
    const char *board;
    uint32_t version;
    uint32_t security_version;
} update_device_t;

typedef enum {
    UPDATE_ACCEPT,
    UPDATE_INCOMPLETE,
    UPDATE_UNVERIFIED,
    UPDATE_WRONG_BOARD,
    UPDATE_ROLLBACK,
    UPDATE_NOT_NEWER,
} update_decision_t;

update_decision_t update_check(const update_device_t *device, const update_artifact_t *artifact);

typedef enum { TRIAL_PENDING, TRIAL_CONFIRM, TRIAL_ROLL_BACK } trial_t;

/* A trial image is confirmed only by passing diagnostics within its allowance; no answer is not success. */
trial_t update_trial(bool diagnostics_done, bool diagnostics_passed, uint32_t boots, uint32_t max_boots);
