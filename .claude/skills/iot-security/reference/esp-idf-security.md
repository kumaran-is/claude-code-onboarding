# ESP32 and ESP-IDF security (guidance level)

Checked against the ESP-IDF `stable` docs (v6.1.1) on 2026-12-29, mostly the ESP32 pages. Features differ by
chip, revision and IDF version: reread the page for **your** target before writing config or code.
Docs root: `https://docs.espressif.com/projects/esp-idf/en/stable/<target>/`.

Every step marked **irreversible** is human-only. An agent writes the config and the runbook and stops there.

## OTA and rollback (`api-reference/system/ota.html`)

- `otadata` is two sectors so selection survives power loss during a write.
- `CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE`: a new app is booted once as pending verification. It calls
  `esp_ota_mark_app_valid_cancel_rollback()` after its diagnostics, or
  `esp_ota_mark_app_invalid_rollback_and_reboot()` when they fail. A reset without confirmation rolls back.
- `CONFIG_BOOTLOADER_APP_ANTI_ROLLBACK`: compares the app's `CONFIG_BOOTLOADER_APP_SECURE_VERSION` with a value
  in eFuse (**irreversible**), advanced when the app is marked valid.
  - The number of increments is small and target-specific (the ESP32 page gives 32 at most).
  - `factory` and `test` partitions are not supported with it.
  - Serial-flashing an image with a higher security version also advances the eFuse, including on a dev board.
- Signature checking on update without hardware secure boot exists
  (`CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT`, `CONFIG_SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT`). It is not a
  hardware root of trust.

## HTTPS OTA (`api-reference/system/esp_https_ota.html`)

- Give the client the server root certificate or the certificate bundle. Plain HTTP is off unless
  `CONFIG_ESP_HTTPS_OTA_ALLOW_HTTP` is set; leave it unset.
- `esp_https_ota_get_img_desc()` reads the new image's description before the body is written, for version and
  compatibility checks.
- Partial download and resumption are supported with conditions; test them with interruption.

## Secure Boot v2 (`security/secure-boot-v2.html`) - irreversible

- The ROM verifies the bootloader, the bootloader verifies the app, against key digests in eFuse.
- On the original ESP32, v2 needs chip revision v3.0 or later.
- Number of key slots and revocation differ by target. The ESP32-S3 page allows up to three digests, makes
  revocation permanent, says to revoke unused slots, and warns that aggressive revocation can leave a device
  unbootable. Plan spare keys before the first board.
- Losing the signing keys means no further accepted updates.
- Keys can stay off the build host: disable `CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES` and sign separately,
  including with an external HSM.
- Review UART download mode and JTAG settings; disabling download mode limits later `esptool` access.

## Flash and NVS encryption (`security/flash-encryption.html`) - irreversible in release mode

- Development mode allows plaintext reflashing and a limited number of disable cycles. Release mode, for
  production, takes new plaintext images only through OTA.
- Encryption alone does not stop firmware modification. Use it with secure boot.
- Do not cut power during the first-boot encryption pass.
- NVS is not covered by flash encryption: configure NVS encryption for Wi-Fi credentials and other secrets.

## Provisioning component (`api-reference/provisioning/provisioning.html`)

| Scheme | What the page describes | Use |
|---|---|---|
| Security 0 | no encryption, no authentication | never in production |
| Security 1 | key exchange with AES-CTR; with or without proof of possession | only with a unique per-device proof |
| Security 2 | SRP6a with AES-GCM; salt and verifier stored on the device | prefer where supported; unique credentials per unit |

- The page describes no manufacturer-backed device identity check and no attempt limit or lockout. If your
  threat model needs them (see `identity-and-commissioning.md`), add them and test them; do not assume the
  component provides them.

## Trying it without burning hardware

- `CONFIG_EFUSE_VIRTUAL` keeps eFuse writes in RAM; `CONFIG_EFUSE_VIRTUAL_KEEP_IN_FLASH` persists them across
  reboots (`api-reference/system/efuse.html`). Without real flash encryption it does not encrypt anything,
  whatever the log says.
- Emulation and virtual eFuses are L2 evidence. They do not qualify the production board. Running on a physical
  board, even with virtual eFuses, is flashing and is done by a human.
