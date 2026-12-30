# Flash, NVS, journaling and power loss

## Choose by shape of data

| Data | Store |
|---|---|
| Small settings, identity references, counters | Key-value store such as NVS |
| Ordered events that must survive offline periods | Bounded append-only journal |
| Secrets and keys | The platform's protected storage; see the project's security rules |

Keep partitions for these separate, so that a full journal cannot damage settings.

## ESP-IDF NVS, as an example

Checked against the ESP-IDF v6.1.1 NVS page (ESP32 target); re-check for your version and target:

- Changes are only guaranteed to reach flash after `nvs_commit()`; check its return value.
- On power loss, the pair being written at that moment can be lost. A group of keys is not one transaction.
- Keys are at most 15 characters. Wear levelling is built in, and wear still depends on write volume.

Store a multi-field setting as one versioned blob, or write the new slot and switch a single pointer last.
Code that erases the partition when initialization fails destroys data: make that a deliberate, logged
recovery with a human decision wherever the data matters.

## Journal rules

- Record: format version, length, `boot_id`, `seq`, payload, checksum. The checksum detects corruption, not
  tampering.
- On start, scan, stop at the first invalid or torn record, keep what precedes it and record a gap.
- Do not treat a record as stored until the write and the platform's flush have succeeded.
- Delete only after the receiver's application acknowledgment, not a transport acknowledgment.
- Define the full behavior up front: drop oldest or refuse new. Count what was lost and report it as a gap.
- Version the format. An update and a rollback must both read what is on flash.

## Wear

Estimate writes per day times record size against the part's endurance and the required product life, with
the write amplification of the storage layer. Batch non-critical writes. Do not write a counter every sample.

## Power loss

- Assume power can vanish between any two instructions. A final write or message is best effort, never a
  guarantee.
- Hold-up time depends on load and radio state. Only a measurement on the real board, under worst-case load,
  says whether a write completes.
- Keep these as different facts: supply-loss signal seen, device restarted, supply restored, device
  unreachable. A missing heartbeat alone does not show a power cut.
- Record the reset reason at boot, and start a new `boot_id`.

## Tests

- Host: inject a failure at every write step and check recovery; fill the store; corrupt one byte; truncate
  the tail; upgrade then roll back.
- Hardware (human-run): interrupt power at many points during writes and record how often data survives.
