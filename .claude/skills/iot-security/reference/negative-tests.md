# Negative cases

A checklist of cases to implement against the project's own code; the kit's fixtures cover only reference decision
logic. Use synthetic identities and
throwaway test keys generated at test time; never a production key, real device identity or real network
password, and do not commit private keys. Each rejection case asserts both the refusal **and** that no state
changed and no secret was sent. Plant the flaw once and watch the test fail.

Levels are those of `iot-testing`: L1 host, L2 emulation, L3 virtual system, L4 hardware (human-run). A case
passing at L1 or L3 says nothing about the bootloader or flash.

## Identity and commissioning

| Case | Expect | Lowest level |
|---|---|---|
| Untrusted signer, altered manifest, unknown version, oversized or malformed label | rejected before any connection secret | L1 |
| Valid label, device presents a different key | stop; no setup or network secret sent | L1 |
| Test-root identity against production trust | rejected | L1 |
| Duplicate device ID or key | quarantined, no merge | L1 |
| Wrong, expired, consumed or replayed setup proof | rejected | L1 |
| Proof captured for one unit used on another | rejected | L1 |
| Attempts past the limit, then reboot or new client | still limited | L1, then L4 |
| Power loss between grant issue and commit | no half-bound device | L1, then L4 |
| Second concurrent setup session | refused or first one ends, per policy | L1 |

## Grants and lifecycle

| Case | Expect | Lowest level |
|---|---|---|
| Revoked credential, new and already-open session | refused and closed | L3 |
| Read grant attempting control or acknowledgment | refused | L3 |
| Old owner or old collector after transfer | refused | L3 |
| Stale collector acknowledges buffered data | device keeps the data | L3 |
| Reset without ownership proof | ownership unchanged | L1, then L4 |
| Retired identity tries to enroll | refused | L3 |
| Rotation interrupted | a working credential or defined recovery remains | L1 |

## Firmware

| Case | Expect | Lowest level |
|---|---|---|
| Unsigned, wrong-key, or one-byte-changed image | never selected for boot | L1, then L2/L4 |
| Manifest digest or size not matching the image | rejected | L1 |
| Wrong model, revision or partition prerequisite | not offered, and refused by the device | L1 |
| Older security version | rejected | L1, then L4 |
| Truncated or interrupted download | current image keeps running; retry verifies all | L1, then L4 |
| Power cut at each boundary in `firmware-update.md` | a verified image boots; identity and config intact | L4 |
| Trial image crashes, hangs or fails diagnostics | previous image returns | L2, then L4 |
| Same attempt reported twice | recorded once | L1 |
| Device silent after install | outcome unknown, not success | L1 |
| Failure or unknown threshold exceeded | no new offers until a human resumes | L1 |
| Expired or foreign server certificate, plain HTTP URL | download refused | L1, then L2 |
