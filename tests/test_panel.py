import asyncio
import json
from types import SimpleNamespace

from enhanced_timers.main import EnhancedTimers, sc_panel_link_v1


def test_quiet_panel_projection_and_lifetime():
    async def run():
        wingman = SimpleNamespace(name="Test panel pilot", run_in_thread=lambda *args:
                                  SimpleNamespace(is_alive=lambda: False, join=lambda *args: None))
        skill = EnhancedTimers(SimpleNamespace(custom_properties=[]), None, wingman)
        skill.clock = lambda: 1000.0

        async def load():
            pass

        skill.load_and_announce = load
        await skill.prepare()
        try:
            with skill._lock:
                skill.timers = {
                    "secret1": {"state": "pending", "due": 1012.9, "action": {"name": "private"}},
                    "secret2": {"state": "missed", "due": 900},
                    "secret3": {"state": "pending", "due": 1030},
                }
            raw = await sc_panel_link_v1.sample(wingman, "timers")
            assert json.loads(raw) == {"v": 1, "count": 3, "remaining_s": 13}
            assert "secret" not in raw and "private" not in raw
            with skill._lock:
                skill.timers = {"one": {"state": "awaiting", "due": 999}}
            assert json.loads(await sc_panel_link_v1.sample(wingman, "timers")) == {
                "v": 1, "count": 1, "remaining_s": None}
            with skill._lock:
                skill.timers = {"one": {"state": "pending", "due": 999},
                                "two": {"state": "pending", "due": 1000000}}
            assert json.loads(await sc_panel_link_v1.sample(wingman, "timers"))["remaining_s"] == 0
            with skill._lock:
                skill.timers.pop("one")
            assert json.loads(await sc_panel_link_v1.sample(wingman, "timers"))["remaining_s"] == 999000
        finally:
            await skill.unload()
        assert await sc_panel_link_v1.sample(wingman, "timers") is None

    asyncio.run(run())


def test_missing_pilot_identity_is_optional():
    async def run():
        skill = EnhancedTimers(SimpleNamespace(custom_properties=[]), None, SimpleNamespace())
        detach = sc_panel_link_v1.attach(skill.wingman, "timers", skill._panel_reading)
        detach()
        assert await sc_panel_link_v1.sample(skill.wingman, "timers") is None

    asyncio.run(run())
