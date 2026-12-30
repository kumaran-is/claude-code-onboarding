---
name: iot-security
description: "IoT device security: identity, enrollment, commissioning, revocation, ownership transfer, signed OTA firmware, rollback, anti-rollback, ESP32 secure boot and flash encryption."
metadata:
  triggers: device identity, device enrollment, device provisioning, commissioning, pairing a device, device certificate, OTA, firmware update, firmware signing, secure boot, flash encryption, eFuse, anti-rollback, decommission device
  related-skills: iot-connectivity, iot-edge, iot-testing, iot-hardware-sensors, security-reviewer
  domain: iot
  role: specialist
  scope: design
  output-format: document
  last-reviewed: "2026-12-29"
---

## Iron Law

**AN AGENT NEVER FLASHES, ERASES, PROVISIONS, BURNS AN EFUSE, SIGNS WITH A PRODUCTION KEY OR RUNS AN OTA. A HUMAN DOES.**

# IoT device security

Applies to a project whose devices have their own identity or receive firmware in the field. Use the
project's approved threat model and policy first. This skill names the decisions and failure behaviour; the
project chooses algorithms, lifetimes, limits and providers, records them, and tests them.

The kit ships no provisioning service, no OTA service and no real identities or images. The `esp32-firmware`
scaffold adds two small **reference fixtures**: enrollment rejection cases (`provisioning/`, shared test key) and
host tests of the update eligibility and trial decisions. They model decisions only, so every case in
`reference/negative-tests.md` is NOT RUN until the project runs it against its own implementation.

## Who does what

| Agent may | Human only |
|---|---|
| Design, write and review code, config and test plans | Flash, erase, monitor-and-reset a device, provision it |
| Generate throwaway test keys and synthetic identities in a temporary directory | Create, hold or use production signing keys and CA keys |
| Build unsigned or test-key images and run host tests | Burn eFuses, enable secure boot or release-mode flash encryption |
| Analyze logs a person captured | Start, expand or resume a rollout; transfer or revoke real devices |

A task that needs the right-hand column stops with the exact command or step, its irreversible effects and the
recovery plan, for the person to decide. Never run it to "check that it works".

## Decision path

```
Which change?
  identity, enrollment, grants, transfer, disposal -> reference/identity-and-commissioning.md
  firmware release, download, boot, rollback, rollout -> reference/firmware-update.md
  ESP32 secure boot, flash/NVS encryption, ESP-IDF OTA APIs -> reference/esp-idf-security.md
  any of the above, before calling it done           -> reference/negative-tests.md
```

## Rules that hold everywhere

- One identity per unit, with its private key generated on or injected into that unit only. No shared fleet
  secret, no key in an image, label, repository, log or fixture. An ID, serial or MAC address is not a credential.
- Verify the device before sending it any secret (network password, grant, setup proof).
- Encryption is not identity: a secure channel to the wrong device is still the wrong device.
- Authorization is scoped, revocable and checked server-side. A topic name or claimed ID grants nothing.
- TLS or a trusted gateway does not replace the device verifying the firmware signature itself.
- Unknown is not success. A download, a reboot or silence is not proof that an update or revocation took effect.
- Every check fails closed. There is no "accept any certificate", "skip verification" or debug bypass in a
  production build.

## Telemetry acknowledgment and trust

Delivery mechanics belong to `iot-edge` and `iot-connectivity`. The security additions:

- Authenticate the sender and check its identity against the payload and topic **before** committing.
- A device deletes buffered data only on an acknowledgment from its authorized collector over an authenticated
  channel, sent after durable commit. A broker or transport ack is not that.
- One collector owns a stream. Handover is explicit and fences the old owner (for example a rising epoch), so a
  stale collector cannot acknowledge and cause the only copy to be dropped.
- Revocation, ownership transfer and reset decide what happens to unsent data: deliver to the old owner, or
  discard with a recorded gap. Never hand one owner's data to the next.

## Failure handling

| Situation | Do |
|---|---|
| Signature, identity or version check fails | Reject, keep the current state, send no secret, record the reason without secret values |
| Verification cannot run (no trust anchor, no trusted time where required) | Deny and report; never skip the check |
| Requirement, trust root or recovery path is undecided | Stop and ask; do not pick a default for an irreversible step |
| No hardware, operator or approval | Report BLOCKED or NOT RUN (`iot-testing` levels) |
| Possible key or credential leak | Tell the human at once; revocation and rotation are their decision |

## Common rationalizations

| Excuse | Reality |
|---|---|
| "It is a dev board, burning the eFuse is harmless" | It cannot be undone and boards get reused. Human only. |
| "The download is over TLS, skip the signature" | TLS authenticates a server, not the build. |
| "Verify the certificate later, pair first" | The secret is already with whoever answered. |
| "The simulator passed, so rollback works" | A simulation proves logic, not the bootloader. |

## Verify

```bash
python3 .claude/skills/writing-skills/scripts/check-skill-spec.py --dir .claude/skills/iot-security   # this skill
```

For a project change, all must be YES:

- [ ] Each applicable case in `reference/negative-tests.md` has PASS, FAIL, BLOCKED or NOT RUN with its level.
- [ ] No private key, setup secret or network password in the diff, logs or fixtures.
- [ ] Irreversible and hardware steps are listed for a human and were not run by an agent.
- [ ] Version-specific API and config claims were checked against current vendor docs for the target chip.
- [ ] `security-reviewer` has no unresolved CRITICAL or HIGH finding.
