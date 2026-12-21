"""Shared read-only Wingman instrument library v1. No I/O, persistence or commands."""

from threading import RLock
from weakref import WeakMethod


_LOCK = RLock()
_READERS = {}
_SOURCES = frozenset(("wilma", "radio", "timers"))


def _key(pilot, source):
    name = getattr(pilot, "name", None)
    if type(name) is str and name.strip() and source in _SOURCES:
        return name, source
    return None


def attach(pilot, source, reader):
    """Offer one argument-free status read for the lifetime of this skill."""
    key = _key(pilot, source)
    if key is None:
        return lambda: None
    lease = object()

    def detach(*_):
        with _LOCK:
            group = _READERS.get(key)
            if group is not None:
                group.pop(lease, None)
                if not group:
                    _READERS.pop(key, None)

    with _LOCK:
        _READERS.setdefault(key, {})[lease] = WeakMethod(reader, detach)
    return detach


def _reader(key):
    with _LOCK:
        group = _READERS.get(key)
        # A profile switch may briefly leave two owners of the same name.
        if group and len(group) == 1:
            return next(iter(group.values()))
    return None


async def sample(pilot, source):
    """A missing, overlapping or unloaded publisher cannot supply a value."""
    key = _key(pilot, source)
    ref = _reader(key)
    reader = ref() if ref is not None else None
    if reader is None:
        return None
    result = await reader()
    if _key(pilot, source) != key or _reader(key) is not ref:
        return None
    if type(result) is str and len(result) <= 1024:
        return result
    return None
