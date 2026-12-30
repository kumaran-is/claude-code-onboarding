# Identity, commissioning and the device lifecycle

Numbers, algorithms and formats are project decisions. Write each one down with its reason before building.

## Keep separate records

| Record | Answers | Changes when |
|---|---|---|
| Manufactured identity | Which unit is this, and which key proves it? | key renewal, replacement |
| Ownership | Which account or site holds it? | claim, transfer |
| Access grants | Who may do what with it? | invite, revoke |
| Collector authority | Who receives and acknowledges its data? | handover |
| Lifecycle state | manufactured, unclaimed, claimed, suspended, retired | every step below |

One "device" row holding all of these lets a transfer silently keep old access.

## Factory identity

- Generate the key on the unit (hardware-backed and non-exportable where the part supports it). Only the public
  key or a signing request leaves it.
- A manufacturer authority binds device ID and key (certificate or signed manifest). Its signing key never
  reaches a device or an ordinary build job.
- The common software image carries public trust anchors and no per-unit or shared secret, so cloning it does
  not clone an identity.
- Reject duplicate IDs and keys; quarantine and investigate, never merge.
- A label or QR code is input, not proof. Validate schema, size, version and signature against trust anchors
  obtained independently; never fetch a key from a URL inside the payload.
- Software-only installs have no factory certificate. Bind them through a deliberate action on a trusted local
  interface and say that the assurance is lower.
- Development uses a separate trust root. Production must reject development identities and the reverse.

## Commissioning order

The order is the control. Do not reorder for convenience.

1. A person authorizes setup physically or on the device's own trusted interface. The window expires.
2. Client connects; the device proves possession of the key bound to the expected identity. Discovery data
   (names, addresses) is not proof.
3. Mismatch: stop and send nothing.
4. Client proves its right to set the device up (a single-use setup secret, separate from the device identity).
5. Only now send network credentials and other configuration.
6. After the network changes, rediscover and verify the identity again. An address is not an identity.
7. Issue a scoped grant, consume the setup secret and persist the binding atomically; then close setup mode.

A reboot or expiry drops the pending session. A partial run leaves no usable grant.

## Bounded attempts and replay

- Cap failed proofs and apply a cooldown that is stored durably and shared across sessions and clients, so a
  reboot, reconnect or new client does not reset it.
- Bound the work accepted before authentication (sessions, message size, rate) so guessing cannot exhaust the
  device.
- Bind each proof to a fresh nonce, the session and the intended device. A captured proof must fail later and
  on another unit.
- Refuse protocol or security-level downgrade offered by the peer.
- A lockout must not be a permanent brick from unauthenticated input: define how a physically present owner
  recovers.
- Store a verifier, not the setup secret, on the device. A printed secret can be photographed, so it needs the
  physical step and the window as well.

## Grants, rotation and revocation

- Each grant names subject, device, scopes and expiry or renewal rule. Read access does not imply control or
  collector authority.
- Rotate with overlap: issue the new credential, confirm it works, then retire the old. A failed rotation keeps
  a working credential or lands in a defined recovery, never in an open state.
- Plan the trust anchor rotation and certificate renewal before shipping, including a device that was offline
  across the change and a device with no reliable clock.
- Revocation is enforced by every verifier (server, broker, gateway, device). Close live sessions too.
- An offline verifier keeps honouring a revoked grant until it syncs. State that limit and bound it with expiry.
- Show revocation as pending until the enforcing side confirms it.

## Ownership transfer and decommissioning

| Step | Transfer | Decommission |
|---|---|---|
| Authorize | proof of current ownership plus physical presence | same, or a recorded operator decision |
| Old access | revoke all grants and collector authority | revoke all, block the identity from re-enrolling |
| Device data | erase network settings, user data and grants; keep factory identity only if policy allows | erase secrets; disable the identity |
| Setup secret | issue a fresh one; never reactivate the consumed one | none |
| Records | audit entry; old owner's history stays theirs | retired state retained so a reused unit is detected |

- A reset button alone must not transfer ownership.
- Lost-ownership-proof recovery is a manual, verified process. An easy recovery path is the attack path.
- Erasing needs the hardware and a person. A unit that is lost can only be revoked, not wiped.
