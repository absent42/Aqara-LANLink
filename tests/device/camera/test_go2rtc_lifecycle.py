"""go2rtc stream ownership lifecycle and play_audio_file playback.

Covers the HA-side wiring of the go2rtc ownership digest (per-camera snapshot
in the hub entry, legacy upgrade, IP change, prune, entry removal) and the
play_audio_file fixes carried over from the Aqara Camera 2-Way Audio
integration (session release, /config/sounds, size cap, pacing, drain).
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml
from homeassistant.exceptions import ServiceValidationError

from custom_components.aqara_lanlink.const import DOMAIN
from custom_components.aqara_lanlink.device.camera import base as base_mod
from custom_components.aqara_lanlink.device.camera import go2rtc
from custom_components.aqara_lanlink.device.camera import go2rtc_ownership as own
from custom_components.aqara_lanlink.device.camera.base import CameraDevice

DID = "lumi1.cam"
IP = "10.1.20.150"
STREAM = "aqara_lanlink_10_1_20_150"


class _TestCamera(CameraDevice):
    MODEL = "lumi.camera.test"
    RTSP_URL_TRAIT_PATH = "7.136.20368"


def _subentry(did: str = DID, ip: str = IP):
    return SimpleNamespace(
        subentry_id="sub-1",
        title="Test Camera",
        data={
            "did": did,
            "model": "lumi.camera.test",
            "camera_ip": ip,
            "rtsp_username": "admin",
            "rtsp_password": "secret",
        },
    )


def _entry(data: dict | None = None):
    return SimpleNamespace(entry_id="e1", data=dict(data or {}), options={})


def _hass(config_dir: Path):
    """Fake hass running executor jobs inline and applying entry updates."""
    hass = MagicMock()
    hass.config = SimpleNamespace(
        config_dir=str(config_dir), is_allowed_path=lambda p: False,
    )
    hass.async_add_executor_job = AsyncMock(side_effect=lambda f, *a: f(*a))

    def update_entry(entry, *, data):
        entry.data = data
        return True

    hass.config_entries.async_update_entry = MagicMock(side_effect=update_entry)
    hass.data = {}
    return hass


def _hub(hass):
    return SimpleNamespace(hass=hass, did="lumi1.hub")


async def _setup_camera(hass, entry, ip: str = IP, did: str = DID):
    sub = _subentry(did=did, ip=ip)
    device = _TestCamera(coordinator=SimpleNamespace(), subentry=sub, derived=[])
    await device.async_setup_camera(_hub(hass), sub, entry=entry)
    return device


def _streams(config_dir: Path) -> dict:
    return yaml.safe_load((config_dir / "go2rtc.yaml").read_text())["streams"]


# ---------------------------------------------------------------------------
# Registration via async_setup_camera
# ---------------------------------------------------------------------------


async def test_first_setup_writes_stream_and_records_snapshot(tmp_path):
    hass, entry = _hass(tmp_path), _entry()
    await _setup_camera(hass, entry)

    sources = _streams(tmp_path)[STREAM]
    assert sources[-1].endswith(go2rtc._EXEC_SUFFIX)
    assert own.get_snapshot(entry, DID) == (STREAM, go2rtc.sources_digest(sources))


async def test_repeat_setup_is_noop_without_entry_write(tmp_path):
    hass, entry = _hass(tmp_path), _entry()
    await _setup_camera(hass, entry)
    hass.config_entries.async_update_entry.reset_mock()
    mtime = (tmp_path / "go2rtc.yaml").stat().st_mtime_ns

    await _setup_camera(hass, entry)

    assert (tmp_path / "go2rtc.yaml").stat().st_mtime_ns == mtime
    hass.config_entries.async_update_entry.assert_not_called()


async def test_legacy_stream_is_upgraded_and_adopted(tmp_path):
    """A stream written by earlier releases (#backchannel=1 only, no
    snapshot) is rewritten with the new exec options and then owned."""
    hass, entry = _hass(tmp_path), _entry()
    await _setup_camera(hass, entry)
    current = _streams(tmp_path)[STREAM]
    legacy = [
        *current[:-1],
        current[-1].removesuffix(go2rtc._EXEC_SUFFIX) + go2rtc._LEGACY_EXEC_SUFFIX,
    ]
    (tmp_path / "go2rtc.yaml").write_text(yaml.safe_dump({"streams": {STREAM: legacy}}))
    entry = _entry()  # no snapshot, as on an upgraded install

    await _setup_camera(hass, entry)

    assert _streams(tmp_path)[STREAM] == current
    assert own.get_snapshot(entry, DID)[0] == STREAM


async def test_user_edited_stream_is_left_alone(tmp_path):
    hass, entry = _hass(tmp_path), _entry()
    await _setup_camera(hass, entry)
    edited = [*_streams(tmp_path)[STREAM], "rtsp://user-added"]
    (tmp_path / "go2rtc.yaml").write_text(yaml.safe_dump({"streams": {STREAM: edited}}))

    await _setup_camera(hass, entry)

    assert _streams(tmp_path)[STREAM] == edited


async def test_ip_change_moves_owned_stream(tmp_path):
    hass, entry = _hass(tmp_path), _entry()
    await _setup_camera(hass, entry)

    await _setup_camera(hass, entry, ip="10.1.20.151")

    streams = _streams(tmp_path)
    assert STREAM not in streams
    assert "aqara_lanlink_10_1_20_151" in streams
    assert own.get_snapshot(entry, DID)[0] == "aqara_lanlink_10_1_20_151"


async def test_unload_leaves_stream_in_place(tmp_path):
    hass, entry = _hass(tmp_path), _entry()
    hass.services = SimpleNamespace(
        has_service=lambda *a: True, async_remove=MagicMock(),
    )
    device = await _setup_camera(hass, entry)
    device._hass = hass

    await device.async_unload()

    assert STREAM in _streams(tmp_path)


async def test_bridge_interpreter_option_is_written_to_exec_source(tmp_path):
    hass, entry = _hass(tmp_path), _entry()
    await _setup_camera(hass, entry)
    entry.options = {"bridge_python": "python3"}

    await _setup_camera(hass, entry)

    exec_source = _streams(tmp_path)[STREAM][-1]
    assert exec_source.startswith("exec:python3 ")
    # The owned stream was rewritten and the snapshot follows it.
    assert own.get_snapshot(entry, DID)[1] == go2rtc.sources_digest(
        _streams(tmp_path)[STREAM]
    )


@pytest.mark.parametrize("stored", ["python3 -c x", "py#thon", 3])
async def test_invalid_stored_interpreter_falls_back(tmp_path, stored, caplog):
    hass, entry = _hass(tmp_path), _entry()
    entry.options = {"bridge_python": stored}

    with patch.object(go2rtc.sys, "executable", "/usr/bin/python3"):
        await _setup_camera(hass, entry)

    assert _streams(tmp_path)[STREAM][-1].startswith("exec:/usr/bin/python3 ")
    assert "Ignoring invalid bridge interpreter" in caplog.text


# ---------------------------------------------------------------------------
# Prune and entry removal
# ---------------------------------------------------------------------------


async def test_prune_removes_streams_of_removed_cameras_only(tmp_path):
    hass, entry = _hass(tmp_path), _entry()
    await _setup_camera(hass, entry)
    await _setup_camera(hass, entry, ip="10.1.20.160", did="lumi1.gone")

    await own.async_prune_streams(hass, entry, {DID})

    streams = _streams(tmp_path)
    assert STREAM in streams
    assert "aqara_lanlink_10_1_20_160" not in streams
    assert set(entry.data[own.CONF_GO2RTC_STREAMS]) == {DID}


async def test_prune_with_nothing_stale_does_not_write(tmp_path):
    hass, entry = _hass(tmp_path), _entry()
    await _setup_camera(hass, entry)
    hass.config_entries.async_update_entry.reset_mock()

    await own.async_prune_streams(hass, entry, {DID})

    hass.config_entries.async_update_entry.assert_not_called()


async def test_remove_all_streams_keeps_foreign_and_edited(tmp_path):
    hass, entry = _hass(tmp_path), _entry()
    await _setup_camera(hass, entry)
    await _setup_camera(hass, entry, ip="10.1.20.160", did="lumi1.other")
    streams = _streams(tmp_path)
    streams["aqara_lanlink_10_1_20_160"].append("rtsp://user-added")
    streams["foreign"] = ["rtsp://foreign"]
    (tmp_path / "go2rtc.yaml").write_text(yaml.safe_dump({"streams": streams}))

    await own.async_remove_all_streams(hass, entry)

    assert set(_streams(tmp_path)) == {"aqara_lanlink_10_1_20_160", "foreign"}


async def test_remove_entry_delegates_to_ownership():
    from custom_components.aqara_lanlink import async_remove_entry

    hass, entry = MagicMock(), _entry()
    with patch.object(own, "async_remove_all_streams", AsyncMock()) as remove_all:
        await async_remove_entry(hass, entry)
    remove_all.assert_awaited_once_with(hass, entry)


def test_snapshot_tolerates_malformed_data():
    assert own.get_snapshot(_entry({own.CONF_GO2RTC_STREAMS: "junk"}), DID) == (None, None)
    assert own.get_snapshot(
        _entry({own.CONF_GO2RTC_STREAMS: {DID: {"stream_name": 1}}}), DID,
    ) == (None, None)


# ---------------------------------------------------------------------------
# play_audio_file
# ---------------------------------------------------------------------------


def _adts_frame(payload_len: int = 8) -> bytes:
    length = 7 + payload_len
    return bytes([
        0xFF, 0xF1, 0x50, 0x80 | ((length >> 11) & 0x03),
        (length >> 3) & 0xFF, ((length & 0x07) << 5) | 0x1F, 0xFC,
    ]) + b"\x00" * payload_len


@pytest.fixture
def sleeps(monkeypatch):
    """Record asyncio.sleep calls made by the camera base module."""
    recorded: list[float] = []

    async def fake_sleep(delay):
        recorded.append(delay)

    monkeypatch.setattr(
        base_mod, "asyncio",
        SimpleNamespace(sleep=fake_sleep, get_running_loop=asyncio.get_running_loop),
    )
    return recorded


def _service_handler(hass, device):
    registry: dict = {}
    hass.services = SimpleNamespace(
        has_service=lambda d, n: (d, n) in registry,
        async_register=lambda d, n, h, schema=None: registry.__setitem__((d, n), h),
    )
    device._register_services_if_first(hass)
    return registry[(DOMAIN, "play_audio_file")]


def _client(connected: bool = True):
    client = MagicMock()
    client.is_connected = connected
    client.connect = AsyncMock(return_value=True)
    client.disconnect = AsyncMock()
    return client


async def _call(hass, device, file_path: str):
    handler = _service_handler(hass, device)
    call = SimpleNamespace(data={"device_id": "ha-dev", "file_path": file_path})
    with patch.object(base_mod, "_resolve_camera_for_call", return_value=device):
        await handler(call)


async def test_play_audio_file_from_sounds_dir_paces_and_releases(tmp_path, sleeps):
    sounds = tmp_path / "sounds"
    sounds.mkdir()
    (sounds / "chime.aac").write_bytes(_adts_frame() * 3)
    hass = _hass(tmp_path)  # is_allowed_path rejects everything
    device = _TestCamera(coordinator=SimpleNamespace(), subentry=_subentry(), derived=[])
    device._talk_client = client = _client()

    await _call(hass, device, str(sounds / "chime.aac"))

    timestamps = [c.args[1] for c in client.send_audio_frame.call_args_list]
    assert timestamps == [0, 1024, 2048]
    assert sleeps[-1] == base_mod.PLAYBACK_DRAIN_DELAY
    client.disconnect.assert_awaited_once()


async def test_play_audio_file_releases_session_on_error(tmp_path, sleeps):
    sounds = tmp_path / "sounds"
    sounds.mkdir()
    (sounds / "chime.aac").write_bytes(_adts_frame())
    hass = _hass(tmp_path)
    device = _TestCamera(coordinator=SimpleNamespace(), subentry=_subentry(), derived=[])
    device._talk_client = client = _client()
    client.send_audio_frame.side_effect = OSError("network down")

    with pytest.raises(OSError):
        await _call(hass, device, str(sounds / "chime.aac"))
    client.disconnect.assert_awaited_once()


async def test_play_audio_file_rejects_sounds_escape(tmp_path, sleeps):
    (tmp_path / "sounds").mkdir()
    outside = tmp_path / "secret.aac"
    outside.write_bytes(_adts_frame())
    hass = _hass(tmp_path)
    device = _TestCamera(coordinator=SimpleNamespace(), subentry=_subentry(), derived=[])
    device._talk_client = _client()

    with pytest.raises(ServiceValidationError, match="Path not allowed"):
        await _call(hass, device, str(tmp_path / "sounds" / ".." / "secret.aac"))


async def test_play_audio_file_rejects_oversized_file(tmp_path, sleeps, monkeypatch):
    sounds = tmp_path / "sounds"
    sounds.mkdir()
    (sounds / "big.aac").write_bytes(_adts_frame() * 4)
    monkeypatch.setattr(base_mod, "MAX_AAC_FILE_BYTES", 10)
    hass = _hass(tmp_path)
    device = _TestCamera(coordinator=SimpleNamespace(), subentry=_subentry(), derived=[])
    device._talk_client = client = _client()

    with pytest.raises(ServiceValidationError, match="too large"):
        await _call(hass, device, str(sounds / "big.aac"))
    client.send_audio_frame.assert_not_called()
    client.disconnect.assert_awaited_once()
