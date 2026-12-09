"""Per-camera go2rtc stream ownership, persisted in the hub config entry.

go2rtc.py only rewrites or removes a stream whose sources still match the
digest recorded when this integration last wrote it, so edits made directly
to go2rtc.yaml survive. One hub entry owns many cameras, so the snapshot is
kept per device DID under ``entry.data[CONF_GO2RTC_STREAMS]`` as
``{did: {"stream_name": ..., "digest": ...}}``. The digest fingerprints the
sources; it holds no credentials.

Streams stay in go2rtc.yaml across unload and reload. They are removed only
when the camera is no longer configured (pruned at the next setup) or the
whole config entry is deleted.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from typing import Any

from . import go2rtc as _go2rtc

_LOGGER = logging.getLogger(__name__)

CONF_GO2RTC_STREAMS = "go2rtc_streams"
_NAME = "stream_name"
_DIGEST = "digest"


def _snapshots(entry: Any) -> dict[str, Any]:
    streams = entry.data.get(CONF_GO2RTC_STREAMS)
    return dict(streams) if isinstance(streams, Mapping) else {}


def get_snapshot(entry: Any, did: str) -> tuple[str | None, str | None]:
    """Return the saved ``(stream_name, digest)`` for ``did``, or Nones."""
    snap = _snapshots(entry).get(did)
    if not isinstance(snap, Mapping):
        return None, None
    name = snap.get(_NAME)
    digest = snap.get(_DIGEST)
    return (
        name if isinstance(name, str) else None,
        digest if isinstance(digest, str) else None,
    )


def save_snapshot(
    hass: Any, entry: Any, did: str, stream_name: str, digest: str,
) -> None:
    """Record ``did``'s stream as owned. A data-only write: no reload."""
    streams = _snapshots(entry)
    snap = {_NAME: stream_name, _DIGEST: digest}
    if streams.get(did) == snap:
        return
    streams[did] = snap
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_GO2RTC_STREAMS: streams},
    )


async def _async_remove(hass: Any, snap: object) -> None:
    if not isinstance(snap, Mapping):
        return
    name = snap.get(_NAME)
    digest = snap.get(_DIGEST)
    if not (isinstance(name, str) and name and isinstance(digest, str) and digest):
        return
    # remove_stream never raises and is a no-op unless the stream is unchanged.
    await hass.async_add_executor_job(
        _go2rtc.remove_stream, hass.config.config_dir, name, digest,
    )


async def async_prune_streams(
    hass: Any, entry: Any, live_dids: Collection[str],
) -> None:
    """Remove owned streams of cameras no longer configured on ``entry``."""
    stale = {
        did: snap
        for did, snap in _snapshots(entry).items()
        if did not in live_dids
    }
    if not stale:
        return
    for snap in stale.values():
        await _async_remove(hass, snap)
    # Re-read after the awaits so a snapshot saved meanwhile is kept.
    remaining = {
        did: snap
        for did, snap in _snapshots(entry).items()
        if did not in stale
    }
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_GO2RTC_STREAMS: remaining},
    )
    _LOGGER.debug("Pruned go2rtc ownership for %d removed camera(s)", len(stale))


async def async_remove_all_streams(hass: Any, entry: Any) -> None:
    """Remove every owned stream; for config entry deletion only."""
    for snap in _snapshots(entry).values():
        await _async_remove(hass, snap)
