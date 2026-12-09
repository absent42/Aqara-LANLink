# Troubleshooting

This page covers the most common problems encountered when setting up or
running the Aqara LANLink integration. Each section describes the symptom,
the likely cause, and the steps to resolve it.

---

## Known limitations

- The LANLink protocol does not distinguish a rejected token from an unreachable
  hub. Both appear as `cannot_connect` in the config flow; if connection fails,
  check that LAN Control is enabled on the hub before assuming a credential
  problem.
- Sub-device enumeration requires the cloud to be reachable at config-flow time
  (Step 2 above).
- On each Home Assistant restart or tunnel reconnect the integration re-arms
  its push subscription and re-seeds device state via the cloud. If the cloud
  is unreachable at restart time, devices may show stale or unknown state until
  the first device push, or re-arm succeeds.
- A purely local credential path (no Aqara cloud account) is not currently
  supported. You can paste an externally obtained userId+token to avoid entering
  a password, but some cloud reachability at restart is still required.
- Integration is currently only tested against the Aqara EU server

---

## Known device issues

- Noise detection not working on G350
- ResouceID settings writes not working for FP2

### Button events on switch and camera endpoints

`Button.ButtonEvent` and `Doorbell.ButtonEvent` now use event entities even
when their endpoint is a Switch or Camera. Existing automations that listen
to the former button-event sensor must be updated to the new event entity
and its `event_type` attribute. The entity changes domain from `sensor` to
`event`; do not assume existing sensor entity IDs or automations migrate
automatically. Ordinary `Output.OnOff` switches and writable configuration
traits retain their existing descriptors and control paths.

Button event entities use Home Assistant's standard button event types and
the `button` device class, so the built-in button triggers work with them
from Home Assistant 2027.1: "Button pressed" (with a press count of 1 or 2)
and "Button held". On older versions, trigger on the event entity's state and
match its `event_type` attribute.

| Aqara press  | `event_type`       | Extra attribute  |
|--------------|--------------------|------------------|
| Single press | `single_press`     |                  |
| Double press | `multi_press`      | `press_count: 2` |
| Long press   | `long_press_start` |                  |

A press type with no standard equivalent keeps its Aqara name. A button
whose press types are not declared in the catalogue fires a generic `press`.
Doorbell buttons fire `ring`.

### Camera sleep schedule switch can leave the camera asleep

The "Scheduled sleep switch" on Aqara cameras turns the camera's sleep
schedule on or off. It does not wake the camera directly. On the Camera Hub
G350:

- The default sleep period covers the whole day (00:00 to 23:59), so
  turning the switch on puts the camera to sleep straight away.
- Turning the switch off again does not wake the camera, which can stay
  asleep with its streams unavailable.
- With a shorter period, turning the switch on only takes effect during that
  period.

To wake the camera, press the G350's "Toggle privacy mode" button, or turn
privacy mode off in the Aqara app. The button switches privacy on or off with
each press and shows no state, so check the camera's stream after pressing
it. Other cameras
probably behave the same way, but this has only been confirmed on the G350.
Before 0.5.4 this switch was called "Timed sleep switch" on the G350 and
"Privacy mode" on the G100 and G400.

---

## "Cannot connect" error at setup or re-authentication

**Symptom:** The config flow or re-auth dialog shows "Could not validate
against the hub" (`cannot_connect`) and will not proceed.

**Cause:** The LANLink protocol cannot distinguish a rejected token from an
unreachable hub. Both conditions look the same to the integration -- the hub
closes or never opens the encrypted session -- so both are reported as
`cannot_connect`.

**Resolution:** Work through the following checks in order:

1. Confirm the hub's IP address is correct and that Home Assistant can reach
   it on the local network. A quick `ping <hub-ip>` from the HA host is
   usually sufficient.
2. Open the Aqara app, navigate to the hub's settings, and confirm that
   "LAN Control" (sometimes labelled "Local Control") is enabled. If LAN
   Control is off, the hub refuses the encrypted session regardless of
   credentials.
3. Verify the credentials. If you used email and password in the flow, try
   logging in to the Aqara app with the same credentials to confirm they are
   valid. If you pasted a user ID and token directly, re-generate them from
   a fresh login.
4. If the hub was recently rebooted or switched network interfaces, its LAN
   IP may have changed. Update the IP in your router's DHCP settings or assign
   a static lease.

---

## Devices show no state updates after a successful connection

**Symptom:** The integration connects without error, but entity states remain
unavailable or do not update when you control the physical device.

**Cause:** Push reports from the hub only flow once the hub's internal device
topology is populated. A standalone hub with no sub-device topology, or a hub
whose mesh has not yet finished joining, will not forward any reports even
after a successful subscribe. This is a normal hub behaviour, not a bug in
the integration.

**What the integration does automatically:** The push subscription is re-armed
when the tunnel reconnects or its device topology grows. While a connected hub
with a non-empty topology stays silent, it is also re-armed after 5 minutes,
then at doubling intervals up to once an hour; any report resets this. Reports
are event-driven: a doorbell may legitimately be quiet for many minutes, so
silence never raises a Repair. The
forwarding diagnostic is on after a recent report and unknown after a quiet
period; a tunnel disconnection reports off. Keepalive replies confirm
the tunnel connection, not a periodic device-report contract.

**Resolution:**

- Wait up to a minute after HA starts for the hub to deliver its topology push
  and for the subscription to seed initial values from the cloud.
- If the hub has no paired sub-devices, it will not forward reports.
  Pair at least one device to the hub in the Aqara app.
- If updates do not arrive after a few minutes, check that "LAN Control" is
  still enabled for the hub (the hub can lose this setting after a firmware
  update).

---

## Quiet devices and the former push_stalled warning

Older versions treated five minutes without reports as a forwarding failure
and raised a Repair after three subscription retries. This inference is not
valid for event-driven sources such as the G4 doorbell. Those warnings are
retired when the integration loads; report silence alone no longer causes
a recommendation to reboot or reset the hub. Silence still triggers a
backed-off subscription re-arm (5 minutes, doubling to at most once an hour),
because re-subscribing is harmless and recovers a hub that stopped forwarding
while still answering keepalives.

The transport watchdog is still active: if no frames (including keepalive
replies) arrive for more than three keepalive intervals, the tunnel is closed
and the coordinator reconnects. Session-up and topology-growth subscription
re-arming and standalone-device topology recovery are also retained.

The forwarding diagnostic remains available even when the tunnel is down,
so it can show **off** for that observed failure. **On** means a recent device
report was observed in this session, whatever the topology; **unknown** means the tunnel is connected
but there is no recent forwarding evidence. This cannot distinguish a quiet
event source from a hub whose report forwarding is wedged while it still
answers keepalives. Neither a successful read response nor a cloud subscription
response (including the automatic silence re-arm) proves unsolicited report
delivery. Detecting that failure requires
a known event or a device-specific, verified periodic-report contract; no such
contract is assumed for a doorbell.

To diagnose a real forwarding problem, generate a physical device event and
check whether its report arrives. A captured doorbell report proves forwarding
at that moment. It does not guarantee that every future event will arrive.
If the event is absent, check LAN Control, topology, and the report log before
considering hub recovery. Never infer corrupt persistent relay state solely
from the time since the last report.

---

## State is stale or missing after a Home Assistant restart

**Symptom:** Entities come up in an unknown or outdated state after HA
restarts, then correct themselves after a short delay -- or never correct if
the Aqara cloud is unreachable.

**Cause:** On every HA restart and on every reconnect, the integration re-arms
the push subscription and seeds current entity values from the Aqara cloud. If
Aqara's cloud is unreachable at restart time, initial values cannot be seeded
and devices start with no freshly confirmed state. Steady-state local push is
unaffected once the subscription is re-armed and the hub begins forwarding
reports.

This is expected behavior. The integration requires a brief cloud round-trip
at startup to seed state and subscribe; it does not cache the last-known state
across restarts.

**Resolution:** Ensure that Home Assistant can reach the Aqara cloud API
(outbound HTTPS) at startup. If the cloud is only temporarily unavailable,
entity state will catch up as soon as the next push report arrives from the
hub or the next successful re-arm completes.

**Note on device-setting entities:** Settings such as child lock, indicator
light, button mode, power-off memory, max power, and find/restart are
controlled locally over LANLink. Their state is seeded from the cloud once at
load and updated optimistically whenever you change them from Home Assistant.
They do not receive live push updates, so a change you make in the Aqara app
while Home Assistant is running will not appear until you reload the
integration. Changes made from Home Assistant are reflected immediately.

---

## Repair issue: "New device capabilities observed" (candidate_paths)

**Symptom:** A Repair notification appears with the title "New device
capabilities observed", listing one or more devices and wire paths the
integration does not recognise.

**Cause:** The integration received push reports containing wire paths that are
not present in the shipped catalogue or your local overlay. This typically
happens when a firmware update adds new traits to a previously catalogued
device.

**Resolution:**

1. Run the `aqara_lanlink.scan_device` service (see [services.md](services.md))
   against each affected device listed in the Repair notification. The service
   queries the Aqara cloud for the device's current traits and produces a
   scan-review Repair.
2. In the scan-review Repair, select which traits to add as entities, then
   accept.
3. Reload the integration for the new entities to appear.

For guidance on contributing new traits back to the shipped catalogue, see
[adding-device-support.md](adding-device-support.md).

---

## Missing entities or unexpectedly named entities

**Symptom:** An entity you expect to see is absent, shows a generic numeric
name (such as `2.1.85`), or has an untranslated label in a foreign language.

**Possible causes and resolutions:**

- **Intentionally excluded trait.** Some traits are dropped by the integration's
  trait policy (for example, low-level diagnostic paths). A dropped trait will
  never produce an entity. If you believe a trait should be exposed, see
  [adding-device-support.md](adding-device-support.md) and the `dropped_paths`
  explanation in [catalogue-and-traits.md](catalogue-and-traits.md).

- **Diagnostic entity, disabled by default.** Several traits are classified as
  diagnostic and are created in a disabled state. To enable one, go to the
  device page in Home Assistant, click on the entity, open its settings, and
  enable it.

- **Uncatalogued trait.** The integration does not have a friendly label or
  type mapping for this wire path. A numeric name such as `2.1.85` means the
  catalogue lacks the entry. Run `aqara_lanlink.scan_device` and accept the
  discovered trait: accepted traits are stored in Home Assistant's
  `.storage` folder and survive integration updates.

- **Foreign-language label.** Labels sourced from a CN-region scrape may
  appear in Chinese. Fix it locally with a file in `/config/aqara_lanlink/overrides/`
  (see [overrides.md](overrides.md#local-customisation)) and please report
  the model so the label is fixed in a release.

---

## Camera or two-way audio not working

**Symptom:** The camera entity appears but the stream is unavailable, or
two-way audio (speaking back through the doorbell) does not work.

**Cause:** The integration auto-registers a go2rtc stream for each camera.
The stream name is derived from the camera's IP address:
`aqara_lanlink_<camera-IP-with-dots-as-underscores>` (for example, a camera at
`192.168.1.50` produces `aqara_lanlink_192_168_1_50`). If go2rtc is not
running or its configuration has not been reloaded, the stream will not be
available.

Two-way audio requires the AlexxIT WebRTC custom card. It must be configured
with a `url:` field referencing the stream name above, not an `entity:` field.
Using `entity:` bypasses the backchannel and two-way audio will not function.

**Resolution:**

1. Verify the go2rtc your WebRTC card uses actually loads
   `<config>/go2rtc.yaml`. Home Assistant's built-in go2rtc does not, and only
   runs `ffmpeg`; two-way audio needs a separately run go2rtc such as the
   go2rtc app, with the bridge interpreter option set. See
   [Which go2rtc to use](services.md#which-go2rtc-to-use).
   Restart that go2rtc after the integration first writes or updates the
   stream; go2rtc only reads its configuration at start.
   The integration only rewrites or removes a stream it wrote and that has not
   been edited since. If you have customised the stream in go2rtc.yaml, it is
   left alone and a warning is logged; delete the stream to let the integration
   write it again.
2. In your WebRTC card configuration, use `url: aqara_lanlink_192_168_1_50`
   (substituting the correct stream name for your camera's IP).
3. For additional service options such as `play_audio_file`, see
   [services.md](services.md).

---

## Re-authentication prompt on the integration card

**Symptom:** A "Re-authentication required" notification appears on the Aqara
LANLink integration card.

**Cause:** The stored session token was rejected by the hub or the Aqara
cloud. This can happen when the token expires, when the Aqara account password
is changed, or after a hub factory-reset.

**Resolution:** Click the notification or the "Authenticate" button on the
integration card. Enter fresh credentials in the re-auth dialog (either an
email/password pair for a new cloud login, or a freshly obtained user ID and
token). The integration reloads automatically on success.

---

## PTZ buttons or services do nothing

**Symptom:** Pan/tilt/zoom buttons or PTZ services appear to accept commands
but the camera does not move, or the buttons and services are absent entirely.

**Possible causes:**

- **Camera model does not declare the ptz capability.** PTZ is an off-catalogue
  feature declared per-model via a `CAPABILITIES` dict in `overrides.py`. If
  the model package does not include it, no PTZ entities or services are
  registered. Check whether the model's `overrides.py` exports `CAPABILITIES`.

- **Camera IP not set in integration options.** The PTZ control plane connects
  directly to the camera's IP address. If that address has not been entered in
  the integration options for the camera's subentry, PTZ cannot establish a
  session.

- **Cloud login invalid.** PTZ session authentication is cloud-assisted. If the
  stored session token has expired or been revoked, PTZ session setup will fail
  even though LANLink (which re-arms its own subscription) may still appear
  connected.

See [ptz.md](ptz.md) for the full protocol description and configuration
requirements.

---

## Still stuck?

If none of the above resolves the issue, open a bug report at
https://github.com/absent42/Aqara-LANLink/issues. Include the following to
help diagnose the problem:

- The device model string (visible on the device page in Home Assistant under
  the "Model" field, for example `lumi.gateway.agl004`).
- Relevant Home Assistant logs at DEBUG level. Enable debug logging for the
  integration by adding the following to your `configuration.yaml`, restarting
  HA, reproducing the issue, then attaching the resulting log:

```yaml
logger:
  default: warning
  logs:
    custom_components.aqara_lanlink: debug
```
