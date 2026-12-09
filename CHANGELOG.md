# Changelog

All notable changes to this project will be documented in this file.

## [0.5.4] - Unreleased

### Added

- Cameras: G350 "Toggle privacy mode" button (rid `14.62.85`). Each press switches privacy mode on or off; the camera reports no reliable privacy state, so it is a button rather than a switch (#11, #15, thanks @Dlico23)
- Cameras: new option **Python interpreter for the two-way audio bridge** sets the interpreter written into the go2rtc exec source, for a go2rtc that runs outside the Home Assistant container such as the go2rtc app. Left empty, Home Assistant's own Python is used as before. Hubs without a built-in camera now show this option when they have camera devices; an invalid stored value falls back to the default (ported from Aqara Camera 2-Way Audio)
- Manifest: `categories` (smart home hubs, cameras) and `connectivity` (Zigbee, cloud) for Home Assistant's integration browser
- Overrides: local per-model overrides in `/config/aqara_lanlink/overrides/<package>.py`, using the same `OVERRIDES` / `SETTINGS_OVERRIDES` / `CAPABILITIES` dicts as the shipped files. They survive integration updates and take priority over traits accepted through `scan_device`; invalid files are skipped and reported in Repairs
- Overrides: edits made to a shipped `overrides.py` are detected on release installs, copied to the local override folder, and reported in Repairs, so the next update does not lose them
- Services: `export_overlay` draft output names the model package and the local override file

### Changed

- Cameras: the sleep schedule setting (rid `14.125.85`) is named "Scheduled sleep switch" on every camera. It was "Privacy mode" on the G100 and G400 and "Timed sleep switch" on the G350. It turns the camera's sleep schedule on or off: with the default all-day schedule, turning it on puts the camera to sleep, and turning it off does not wake it. Entity ids are unchanged; see the troubleshooting guide
- Docs: stop advising edits to a model's `overrides.py` on a live install. Integration updates replace the whole `custom_components/aqara_lanlink/` folder, so such edits are lost. If you edited any `device/models/*/overrides.py` file, copy it somewhere outside that folder before updating
- Services: `scan_device` and `export_overlay` output is described as a draft that needs completing and hardware testing, not a ready pull request; the `export_overlay` action is shown as "Export overlay as draft overrides" and its snippet header says so
- Events: Button.ButtonEvent and Doorbell.ButtonEvent are exposed as event entities on any endpoint type, including Switch and Camera endpoints (e.g. G4 doorbells); the former button-event sensor moves from the `sensor` to the `event` domain, so automations using it must be updated (#8, thanks @copystring)
- Events: button event entities use Home Assistant's standard button event types with device class `button`, so core's generic button triggers (Home Assistant 2027.1 and later) work: Single press is `single_press`, Double press is `multi_press` with `press_count: 2`, Long press is `long_press_start`. Automations matching the old Aqara labels must be updated; press types with no standard equivalent keep their label
- Hub: report silence on a connected hub triggers a backed-off subscription re-arm (5 min, doubling to at most hourly, reset by any report) instead of a fixed-interval watchdog with Repair escalation (#8, thanks @copystring)
- Cameras: go2rtc streams are only written or removed while they still match what this integration last wrote (tracked per camera by a credential-free digest in the hub entry), so edits made directly to go2rtc.yaml are kept. Streams now stay in go2rtc.yaml across reload and unload, move with a camera IP change, and are removed when the camera or the integration is deleted. Streams from earlier releases are upgraded in place (ported from Aqara Camera 2-Way Audio, thanks @artemdanielov)
- Cameras: the go2rtc backchannel source declares PCMA/8kHz audio and stops the bridge with SIGTERM and a ten-second grace period, so the camera's voice session is closed cleanly. Existing streams are rewritten on the next start; restart Home Assistant once afterwards (ported from Aqara Camera 2-Way Audio, thanks @artemdanielov)
- Cameras: `play_audio_file` accepts files under `/config/sounds` without an `allowlist_external_dirs` entry and rejects files over 10 MiB (ported from Aqara Camera 2-Way Audio, thanks @petrouv)

### Fixed

- Events: every Doorbell.ButtonEvent trait on a Doorbell endpoint now gets its own event entity; previously only the first was exposed and the rest were silently dropped
- Hub: quiet event-driven devices no longer raise a push_stalled Repair advising a hub reboot or factory reset; existing push_stalled issues are cleared on load (#8, thanks @copystring)
- Hub: forwarding diagnostic shows on for a recent report in the current session, off when the tunnel is down (it stays available instead of going unavailable), and unknown otherwise (#8, thanks @copystring)
- Entities: link devices to the hub with `via_device_id` instead of the deprecated `via_device`. On Home Assistant 2026.11 and later the old parameter raised a `RuntimeError`, so camera entities (G350, G410, E1) were not created (#12). Home Assistant versions that predate `via_device_id` keep using `via_device`; a device whose hub cannot be found in the registry is registered without a hub link and a warning is logged (#14, thanks @Dlico23)
- Repairs: the new-device-capabilities Repair resolves device names with the config-entry-scoped registry lookup on Home Assistant versions that have it, instead of the deprecated `async_get_device` (removed in 2027.8)
- Devices: deleting a sub-device from its device page reads the device's single owning entry and subentry on Home Assistant versions that have them, instead of the deprecated `config_entries_subentries` (warning since 2026.10, removed in 2027.10)
- Repairs: new-device-capabilities, scan review and scan failure issues are tied to their config entry on Home Assistant 2026.11 and later, so removing the integration also removes them instead of leaving them behind
- Diagnostics: scan review and scan failure Repair issues are keyed on the Home Assistant device id instead of the Aqara device id, which diagnostics downloads included in the issue id. Issues keyed on the Aqara device id are removed on load. On Home Assistant 2027.1 and later, device ids and names in issue text are also listed for redaction
- Services: a new `scan_device` run clears the device's previous scan failure Repair
- Entities: renaming an entity's entity_id on Home Assistant 2026.11 and later changes it in place instead of removing and re-adding the entity
- Sensors: micrograms per cubic metre come from `UnitOfDensity` on Home Assistant versions that have it, instead of the deprecated `CONCENTRATION_MICROGRAMS_PER_CUBIC_METER` (removed in 2027.8)
- Services: `scan_device` finds a device's config entry through its single owning entry on Home Assistant versions that have it, instead of the deprecated `DeviceEntry.config_entries` (removed in 2027.10)
- Cameras: `play_audio_file` releases the camera's voice session once the file is sent, including on error; it previously held the camera in talk mode and blocked browser two-way audio until reload. Playback is paced against a fixed clock and waits for the camera to finish before closing, so long files no longer drift and the tail is no longer cut off (ported from Aqara Camera 2-Way Audio, thanks @petrouv)
- Cameras: the two-way audio bridge reassembles split and coalesced control packets, ignores stale acknowledgements, ends the session when the camera stops answering heartbeats, and streams encoder output without blocking on partial reads (ported from Aqara Camera 2-Way Audio, thanks @alikorkmaz)
- Docs: two-way audio needs a go2rtc that loads `go2rtc.yaml`; Home Assistant's built-in go2rtc does not and only runs `ffmpeg`, so a separately run go2rtc is required. The README, services, troubleshooting and FAQ pages explain the setup and note that Home Assistant's Labs two-way audio is not supported
- Cameras: go2rtc config errors are logged without exception text, which can include RTSP credentials (ported from Aqara Camera 2-Way Audio, thanks @artemdanielov)

### Removed

- Hub: push_stalled Repair issue (#8, thanks @copystring)

## [0.5.3] - 2026-08-07

### Fixed

- Hub: entity state no longer stalls after an HA-initiated write. Self-echo suppression dropped the hub's echo report, which is the only state source for report-driven entities (lights and wire-path traits set no optimistic state), leaving state frozen at the pre-write value. A toggle automation re-sent turn_on on every trigger instead of turning off

### Removed

- Hub: self-echo report suppression via src origin (added in 0.5.0)

## [0.5.2] - 2026-07-08

### Added

- Composite entities: packed and JSON-blob rids exposed as native HA number, switch, text, and time entities via a codec registry and CompositeController read-modify-write
- Time platform for schedule-style rids
- Codecs for packed periods, brightness, schedule JSON, region unwrap, gesture bounding box, and PTZ preset
- Camera: composites for agl003, agl004, acn007, and acn010; packed and schedule rids moved to composite entities

## [0.5.1] - 2026-07-02

### Added

- Camera: expand G350 (agl010) settings block to 90 ResourceIDs

## [0.5.0] - 2026-07-01

### Added

- Camera: local LANLink settings control for relayed cameras
- Camera: settings block for G400 (agl013), G100 (agl005) and G350 (agl010)
- Hub: self-echo report suppression via src origin

## [0.4.2] - 2026-06-25

### Fixed

- Cloud signing rows corrected for US, HMT, OTHER, AU, and ME regions; added code-106 auto-probe fallback

## [0.4.1] - 2026-06-22

### Fixed

- Catalogue: .111 status channel reclassified as sensor; single-option commands exposed as buttons; lunar.acn01 entries curated

## [0.4.0] - 2026-06-19

### Added

- Text platform for string and packed rid-settings
- Catalogue: rid-settings regenerated across all models
- Catalogue: friendly attribute names and resource_code metadata
- Catalogue: settings and dropped_rids generated for aeu002, acn132, and additional models
- Device: per-model dropped_rids loaded and indexed

### Fixed

- Number: no-range rid-settings rendered as BOX input with wide bounds instead of slider
- Number: no-range numbers default to HA 0-100 range; packed values routed to text
- Catalogue: acn132 name-only dual settings removed via overrides
- Catalogue: enum-bearing dual settings deduplicated; description text-bleed stopped
- Text: cached state capped at 255 characters to prevent HA state ValueError

## [0.3.0] - 2026-06-17

### Added

- Settings: local rid-keyed device settings exposed as HA entities
- scan_device: owner-side wire_path to rid pairs exported as RESOURCE_IDS

### Fixed

- Rearm: sweep now runs on the event loop; re-arm triggered at setup

## [0.2.0] - 2026-06-15

### Added

- Activation: standalone Wi-Fi device relay activation (FP2 support)
- Entities: friendly names disambiguated across endpoints

### Fixed

- LANLink: stable per-install PhoneId; bound wedge re-arm on reconnect
- Activation: :443 probe removed before relay poke
- Catalogue: OccupancySensing spec bleed removed; S1 Plus name added
- Doorbell: ring event_type preserved for multi-press doorbells

## [0.1.0] - 2026-06-07

Initial public release.

- Hub discovery and LANLink session with local push for device state
- Device catalogue spanning sensors, switches, lights, locks, covers, climate, and more
- Camera streaming (RTSP) and go2rtc two-way audio (backchannel)
- PTZ control for supported cameras
- HACS-compatible custom integration

[0.5.2]: https://github.com/absent42/Aqara-LANLink/releases/tag/v0.5.2
[0.5.1]: https://github.com/absent42/Aqara-LANLink/releases/tag/v0.5.1
[0.5.0]: https://github.com/absent42/Aqara-LANLink/releases/tag/v0.5.0
[0.4.2]: https://github.com/absent42/Aqara-LANLink/releases/tag/v0.4.2
[0.4.1]: https://github.com/absent42/Aqara-LANLink/releases/tag/v0.4.1
[0.4.0]: https://github.com/absent42/Aqara-LANLink/releases/tag/v0.4.0
[0.3.0]: https://github.com/absent42/Aqara-LANLink/releases/tag/v0.3.0
[0.2.0]: https://github.com/absent42/Aqara-LANLink/releases/tag/v0.2.0
[0.1.0]: https://github.com/absent42/Aqara-LANLink/releases/tag/v0.1.0
