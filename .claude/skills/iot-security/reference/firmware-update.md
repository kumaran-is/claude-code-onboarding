# Firmware update and recovery lifecycle

Decide this before the first unit ships. Flash size, boot chain, identity and trust anchors are hard or
impossible to retrofit.

## Release

- Build from pinned toolchain and dependencies, keeping hashes and provenance.
- Release approval and signing are separate from the build. The signing key is never on a device or in ordinary
  CI logs or variables.
- Published artifacts are immutable. A fix is a new release.
- The signed manifest binds: release ID, hardware model and revisions, partition and bootloader prerequisites,
  firmware version, security version, size, digest and signing key ID.
- A download link is a short-lived capability, separate from the artifact's identity. Keep it out of logs.

## Eligibility

The server offers an update only when identity, hardware revision, current version, layout, cohort and the
owner's maintenance policy all allow it. A notification may prompt a check; it never skips one. The device
repeats the compatibility and signature checks itself, because the server or cache may be wrong or hostile.

## Device sequence

```
offered -> downloading -> staged -> trial boot -> confirmed
                |             |          |
              failed       deferred   rolled back
```

1. Check eligibility, power, storage and whether updating now is safe for the equipment. Unsure means defer.
2. Write only to the inactive slot (or the recovery design's staging area). The running image stays intact.
3. Verify length, digest, signature, target and security version **before** selecting it for boot.
4. Boot it on trial. It must confirm itself after diagnostics that matter: storage, configuration, network stack
   and update client initialize, safe output state. Reaching the update server is a bounded, retried check with a
   stated rule for an outage. Booting is not passing.
5. Reset, crash or timeout before confirmation returns to the previous eligible image.
6. Report the outcome with a stable attempt ID, retried until acknowledged. Keep reported version and target
   version as separate fields; silence is unknown.

Diagnostics must not require a condition that is often absent (such as a remote service), or good images roll
back. They must not be so weak that a device that can no longer update gets confirmed. Never actuate equipment
to test it.

## Recovery options

| Design | Gives | Costs |
|---|---|---|
| A/B slots with trial boot | previous image available | about double application space |
| Single slot plus recovery or factory image | smaller | device is degraded until re-download succeeds |
| Physical service only | simple | a failed update needs a visit |

None of these cover a damaged bootloader or flash, or an incompatible data migration. Keep a factory or service
recovery path that does not switch off production verification.

## Anti-rollback

- A security version is separate from the release version and rises only when an older image must never run
  again.
- Advance the stored minimum only after the new image is confirmed, or a failed trial has nowhere to go.
- Once advanced, the older image is ineligible: ship a recovery image at the new security version first.
- Hardware counters are finite and permanent. Raising one is a release decision a human signs off.

## Power loss and interruption

Cut power at each boundary: during download, during slot write, between verify and boot selection, while
writing selection metadata, during first boot, during data migration, just before and after confirmation. The
result must be a bootable, verified image and intact identity and configuration every time. Resume a partial
download only if the partial bytes are tied to the same release digest and the whole image is verified again.
Migrations stay readable by the previous image until the new one is confirmed.

## Staged rollout

- Lab hardware, then a small canary, then larger cohorts, each covering every supported hardware revision.
- Write down before starting: observation window, failure and rollback thresholds, maximum unknown devices, who
  may pause and who may expand.
- Expansion is an explicit approval. Elapsed time alone never expands.
- Pause stops new offers. It cannot recall images already downloaded or reach offline devices.
- Rising unknowns are a stop signal, the same as failures.

## Signing key compromise

Stop releases, have a human start the incident process, and use the pre-planned key rotation or revocation.
A fleet with one non-rotatable key has no software fix, so plan the spare key path before manufacturing.
