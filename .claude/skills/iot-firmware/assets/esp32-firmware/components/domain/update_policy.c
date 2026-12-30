#include "update_policy.h"

#include <string.h>

update_decision_t update_check(const update_device_t *device, const update_artifact_t *artifact)
{
    if (!artifact->complete) {
        return UPDATE_INCOMPLETE;
    }
    if (!artifact->verified) {
        return UPDATE_UNVERIFIED;
    }
    if (!artifact->board || !device->board || !artifact->board[0] || strcmp(artifact->board, device->board) != 0) {
        return UPDATE_WRONG_BOARD;
    }
    if (artifact->security_version < device->security_version) {
        return UPDATE_ROLLBACK;
    }
    return artifact->version > device->version ? UPDATE_ACCEPT : UPDATE_NOT_NEWER;
}

trial_t update_trial(bool diagnostics_done, bool diagnostics_passed, uint32_t boots, uint32_t max_boots)
{
    if (boots > max_boots) {
        return TRIAL_ROLL_BACK;
    }
    if (diagnostics_done) {
        return diagnostics_passed ? TRIAL_CONFIRM : TRIAL_ROLL_BACK;
    }
    return boots >= max_boots ? TRIAL_ROLL_BACK : TRIAL_PENDING;
}
