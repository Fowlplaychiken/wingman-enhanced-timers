"""Enhanced Timers: persistent, clock-time, confirm-before-input timers.

Tool names and semantics follow ShipBit's MIT Timer skill (set_timer,
get_timer_status, cancel_timer, change_timer_settings, remind_me).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import random
import re
import string
import threading
import time
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import TYPE_CHECKING, Optional
from urllib.parse import urlsplit
from zipfile import ZipFile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from api.enums import SpeechPriority
from api.interface import AudioFile
from skills.skill_base import Skill, tool

from .alarm_sounds import SOUNDS

try:
    import sc_panel_link_v1
except ModuleNotFoundError as error:
    if error.name != "sc_panel_link_v1":
        raise
    from . import sc_panel_link_v1  # source checkout

if TYPE_CHECKING:
    from api.interface import SettingsConfig, SkillConfig
    from wingmen.wingman_context import WingmanContext

REMIND = "remind_me"
PROMPT = "prompt"
FILE_VERSION = 1
USER_ONLY_TOOLS = {"confirm_timer", "run_missed_timer"}
ALERT_PREFIX = "ALERT, ALERT. "
SOUND_OPTIONS = ", ".join(("voice", *SOUNDS))

# Wingman's public Tools.invoke plays a nonempty instant response itself.
# A local reader can also own audio and return only one of these two receipts.
# Match the owner, operation and whole receipt. Never import another skill.
_LOCAL_REPORTS = {
    "Wilma played the requested readout locally. Do not repeat or infer its contents.",
    "The local readout was interrupted. Do not repeat or infer its contents.",
}
_TIMER_REPLIES = {
    "confirm_timer": ("Timer confirmation accepted.", r"confirm (?:the )?timer"),
    "run_missed_timer": ("Missed timer handled; check its reported outcome.", r"run (?:the )?missed timer"),
}


def _handled_audio(name, result):
    if getattr(result, "instant_response", None):
        return True
    text = getattr(result, "response", None)
    return (getattr(result, "skill", None) == "WailingWilma"
            and name in {"wilma_state", "wilma_explain"}
            and isinstance(text, str) and text in _LOCAL_REPORTS)


def _local_reply_supported(wingman):
    """Only send a one-turn marker to a compatible, active local Waterfall."""
    try:
        config = wingman.config
        provider = config.features.conversation_provider
        if getattr(provider, "value", provider) != "local_llm":
            return False
        url = urlsplit(config.local_llm.endpoint)
        if url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost", "::1"} or not url.port:
            return False
        tool = wingman.tools.describe("provider_fallback_status")
        if tool.source != "ProviderFallback" or "local voice reply v1" not in tool.description:
            return False
        for skill in config.skills:
            if skill.name == tool.source:
                props = {p.id: p.value for p in skill.custom_properties}
                return props.get("main_enabled", True) is True and url.port == props.get("listen_port")
    except (ValueError, AttributeError, RuntimeError, KeyError, TypeError):
        pass
    return False


def _timer_call(wingman, name, *, completed):
    """Bind one plain confirmation to its original turn, never a mixed request."""
    try:
        user, assistant, result = wingman.conversation.history()[-3:]
        call, = assistant.get("tool_calls") or ()
        uid, question = call.get("id"), user.get("content")
        reply, pattern = _TIMER_REPLIES[name]
        if (user.get("role") != "user" or assistant.get("role") != "assistant"
                or assistant.get("function_call") or call.get("type") != "function"
                or call["function"].get("name") != name or not isinstance(uid, str) or not 0 < len(uid) <= 256
                or result.get("role") != "tool" or result.get("tool_call_id") != uid
                or result.get("name") != name or completed and result.get("content") != reply
                or not isinstance(question, str) or not 0 < len(question) <= 256):
            return None
        spoken = " ".join(question.lower().split()).strip(" .!?,")
        if not re.fullmatch(r"(?:please )?" + pattern + r"(?: please)?", spoken):
            return None
        fields = json.dumps([question, uid, name, reply], separators=(",", ":"))
        return hashlib.sha256(fields.encode()).hexdigest()
    except (ValueError, AttributeError, RuntimeError, KeyError, TypeError):
        return None


def alarm_preferences(alert_sound: str | None, reason: str | None) -> tuple[str | None, str | None]:
    if alert_sound is not None:
        if not isinstance(alert_sound, str) or alert_sound.strip().lower() not in {"voice", *SOUNDS}:
            raise ValueError(f"Choose an alert sound: {SOUND_OPTIONS}. For a quiet timer, ask for silent mode.")
        alert_sound = alert_sound.strip().lower()
    if reason is not None:
        if not isinstance(reason, str) or len(reason.strip()) > 300:
            raise ValueError("The alarm reason must be text of up to 300 characters.")
        reason = reason.strip()
    return alert_sound, reason


def _time_zone(name: str) -> tzinfo:
    if not isinstance(name, str):
        raise ValueError("Timezone must be a name or UTC offset.")
    name = name.strip()
    if name == "UTC":
        return timezone.utc
    if re.fullmatch(r"[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]", name):
        return datetime.fromisoformat(f"2000-01-01T00:00{name}").tzinfo
    if re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)+", name):
        try:
            return ZoneInfo(name)
        except ZoneInfoNotFoundError:
            try:
                with ZipFile(Path(__file__).with_name("timezones.whl")) as wheel:
                    with wheel.open(f"tzdata/zoneinfo/{name}") as data:
                        return ZoneInfo.from_file(data, key=name)
            except (OSError, KeyError, ValueError):
                pass
    raise ValueError("Unknown timezone. Use a name like America/Los_Angeles or an offset like +05:30.")


def _wall_time(wall: datetime, zone: tzinfo | None) -> datetime:
    # Round-trip through the clock to detect skipped or repeated wall times.
    candidates = {}
    for fold in (0, 1):
        stamp = wall.replace(tzinfo=zone, fold=fold).timestamp()
        converted = datetime.fromtimestamp(stamp, zone)
        if converted.replace(tzinfo=None) == wall:
            candidates[stamp] = converted if zone is not None else converted.astimezone()
    if not candidates:
        raise ValueError("That time is skipped by a clock change. Choose a different time.")
    if len(candidates) > 1:
        raise ValueError("That time occurs twice. Specify which UTC offset you mean.")
    return next(iter(candidates.values()))


def parse_at_time(text: str, now: datetime, *, system_local: bool = False) -> datetime:
    """Resolve a clock time or ISO date against the supplied current time."""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("empty time")
    zone = None if system_local else now.tzinfo
    raw = {"NOON": "12:00", "MIDNIGHT": "00:00"}.get(raw.upper(), raw)
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"):
        try:
            t = datetime.strptime(raw.upper().replace(".", ""), fmt).time()
        except ValueError:
            continue
        wall = datetime.combine(now.date(), t)
        if wall <= now.replace(tzinfo=None):
            wall += timedelta(days=1)
        return _wall_time(wall, zone)
    try:
        due = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"Could not understand time '{text}'") from None
    if due.tzinfo is None:
        due = _wall_time(due, zone)
    if due.timestamp() <= now.timestamp():
        raise ValueError("That date and time is already in the past.")
    return due


class EnhancedTimers(Skill):
    def __init__(self, config: "SkillConfig", settings: "SettingsConfig",
                 wingman: "WingmanContext") -> None:
        super().__init__(config=config, settings=settings, wingman=wingman)
        self.timers: dict[str, dict] = {}
        self.clock = time.time
        self.active = False
        self.gaps: list[str] = []
        self._preparing = False
        self.dry_run_log: list[dict] = []
        self._lock = threading.RLock()
        self._thread = None
        self._worker_loop = None
        self._worker_task = None
        self._stopping = False
        self._audio_turn = None
        self._detach_panel = lambda: None
        self._user_response = ContextVar("timer_user_response", default=False)

    # ------------------------------------------------------------ config
    def _prop(self, prop_id: str, default, allow_empty: bool = False):
        for p in getattr(self.config, "custom_properties", None) or []:
            if p.id == prop_id and p.value is not None and (allow_empty or p.value != ""):
                return p.value
        return default

    def _confirm_words(self) -> list[str]:
        raw = str(self._prop("confirm_before_tools",
                             "key,press,hold,execute_keyboard,send_input"))
        return [w.strip().lower() for w in raw.split(",") if w.strip()]

    def _path(self) -> str:
        custom = self._prop("storage_path", "")
        if custom:
            return str(custom)
        name = self.wingman.name
        if not isinstance(name, str) or not name:
            raise ValueError("A Wingman name or explicit storage_path is required for timer storage.")
        identity = hashlib.sha256(name.encode("utf-8")).hexdigest()
        # Legacy timers.json stays untouched; importing it requires an explicit storage_path.
        return os.path.join(self.get_generated_files_dir(), f"timers-{identity}.json")

    # ------------------------------------------------------- lifecycle
    async def prepare(self) -> None:
        with self._lock:
            if self.active or self._preparing:
                return
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("The previous timer worker is still stopping.")
            self._preparing = True
            self._stopping = False
        try:
            await super().prepare()
            await self.load_and_announce()
            with self._lock:
                if self._stopping:
                    return
                self._detach_panel = sc_panel_link_v1.attach(self.wingman, "timers", self._panel_reading)
                self.active = True
                try:
                    self._thread = self.wingman.run_in_thread(self.start_timer_worker)
                    if self._thread is None:
                        raise RuntimeError("Timer worker could not start.")
                except Exception:
                    self.active = False
                    self._detach_panel()
                    self._detach_panel = lambda: None
                    raise
        finally:
            with self._lock:
                self._preparing = False

    async def unload(self) -> None:
        with self._lock:
            self.active = False
            self._stopping = True
            self._detach_panel()
            self._detach_panel = lambda: None
            loop, task = self._worker_loop, self._worker_task
        if loop is not None and task is not None:
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:  # the owned loop already finished
                pass
        if self._thread is not None:
            await asyncio.to_thread(self._thread.join, 5)
            if self._thread.is_alive():
                raise RuntimeError("Timer worker shutdown is unconfirmed; do not start another worker.")
        await super().unload()

    async def get_prompt(self) -> str | None:
        turn = self._audio_turn
        if turn:
            name, digest, issued = turn
            if (0 <= time.monotonic_ns() - issued < 5_000_000_000
                    and _timer_call(self.wingman, name, completed=True) == digest):
                done = "The scheduled tool handled its own audio. Do not repeat, infer or retry it."
                if _local_reply_supported(self.wingman):
                    return f"{done}\n[wingman-local-reply/v1 {issued} {digest}]"
                return done
        prompt = await super().get_prompt()
        return (f"{prompt or ''}\n\nUse get_current_time for the real-world current time. "
                "Use at_time for clock-time reminders and pass the user's timezone when specified. "
                f"For alarm sounds, offer {SOUND_OPTIONS}. Use the preset only if requested. "
                f"Use returned timer times when confirming.\n\nActive timers:\n{await self.get_timer_status()}")

    async def start_timer_worker(self) -> None:
        with self._lock:
            self._worker_loop = asyncio.get_running_loop()
            self._worker_task = asyncio.current_task()
        try:
            while self.active:
                await asyncio.sleep(max(0.05, float(self._prop("poll_seconds", 2))))
                if not self.active:
                    break
                try:
                    await self.tick()
                except Exception as e:  # keep the worker alive
                    self.log.error(f"Timer tick failed: {e}", server_only=True)
        except asyncio.CancelledError:
            pass  # let the supplier's thread helper close its event loop normally
        finally:
            with self._lock:
                self._worker_loop = self._worker_task = None

    # ------------------------------------------------------ persistence
    def _save(self) -> None:
        with self._lock:
            path = self._path()
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"version": FILE_VERSION, "timers": list(self.timers.values())}, f, allow_nan=False)
            os.replace(tmp, path)

    @staticmethod
    def _valid_timer(t: dict) -> bool:
        if not isinstance(t, dict):
            return False
        a = t.get("action")
        return (isinstance(t.get("id"), str) and bool(t["id"])
                and t.get("state") in {"pending", "missed", "awaiting", "confirmed"}
                and all(type(t.get(k)) in (int, float) and math.isfinite(t[k]) for k in ("due", "interval"))
                and t["interval"] > 0
                and type(t.get("is_loop")) is bool and type(t.get("silent")) is bool
                and type(t.get("loops")) is int and (t["loops"] == -1 or t["loops"] > 0)
                and isinstance(a, dict) and a.get("type") in {"reminder", "tool", "prompt"}
                and isinstance(a.get("name"), str) and bool(a["name"])
                and a["name"] not in USER_ONLY_TOOLS and isinstance(a.get("args"), dict)
                and (t["state"] not in {"awaiting", "confirmed"}
                     or (type(t.get("deadline")) in (int, float) and math.isfinite(t["deadline"])))
                and (t["state"] != "confirmed" or a["type"] == "prompt"))

    def _load(self) -> str | None:
        """Quarantine invalid data only. A busy or inaccessible file must stay in place."""
        path = self._path()
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            items = data["timers"]
            if (data.get("version") != FILE_VERSION or not isinstance(items, list)
                    or not all(self._valid_timer(t) for t in items)
                    or len({t["id"] for t in items}) != len(items)):
                raise ValueError("Invalid saved timer schema or version")
            self.timers = {t["id"]: t for t in items}
        except FileNotFoundError:
            self.timers = {}
        except (ValueError, KeyError, TypeError):
            os.replace(path, path + ".bad")
            self.timers = {}
            return "Your saved timers file could not be read. I kept a copy and started with no timers."
        return None

    async def load_and_announce(self) -> None:
        notice = self._load()
        now = self.clock()
        missed = []
        for t in self.timers.values():
            if t["state"] in {"awaiting", "confirmed"} or (t["state"] == "pending" and t["due"] <= now):
                t["state"] = "missed"
            if t["state"] == "missed" and not t.get("announced"):
                missed.append(t)
        if self.timers:
            self._save()
        if notice:
            await self._say(notice)
        if missed:
            names = "; ".join(
                f"{self._label(t)} (was due {self._plain(t['due'], t.get('time_zone'))})"
                for t in missed
            )
            try:
                await self._say(
                    f"{len(missed)} timer{'s' if len(missed) != 1 else ''} came due while Wingman was "
                    f"closed and did not run: {names}. Say run missed timer to run one, or cancel it."
                )
            except Exception:
                self.log.error("Missed timer notice is pending. Future timers remain scheduled.", server_only=True)
                return
            # A cold speech service can fail. Keep the missed notice until speech returns,
            # without reviving a timer the user cancelled while it was being announced.
            with self._lock:
                for timer in missed:
                    if self.timers.get(timer["id"]) is timer and timer["state"] == "missed":
                        timer["announced"] = True
                self._save()

    # ---------------------------------------------------------- helpers
    async def _say(self, text: str) -> None:
        self.log.info(text)
        await self.wingman.conversation.add_assistant(text)
        if self._user_response.get():
            await self.wingman.tts.speak(text)  # public facade defaults to ANSWER
        else:
            await self.wingman.tts.speak(text, priority=SpeechPriority.EVENT)

    async def _play_cue(self, selected: str) -> bool:
        if selected not in SOUNDS:
            return False
        file = Path(__file__).resolve().with_name("sounds") / f"{selected}.wav"
        try:
            if not file.is_file():
                raise FileNotFoundError(file.name)
            await self.wingman.audio.play(AudioFile(path=str(file.parent), name=file.name), volume=0.65)
            await asyncio.sleep(SOUNDS[selected].duration)
            return True
        except Exception as error:
            self.log.error(f"Timer sound '{selected}' unavailable: {error}", server_only=True)
            return False

    async def _announce_alarm(self, timer: dict, text: str, *, cue: bool = True) -> None:
        if cue and not timer["silent"] and not await self._play_cue(timer.get("alert_sound", "voice")):
            text = ALERT_PREFIX + text
        await self._say(text)

    def _plain(self, epoch: float, zone_name: str | None = None) -> str:
        zone = None
        if zone_name:
            try:
                zone = _time_zone(zone_name)
            except ValueError:
                zone_name, zone = "UTC", timezone.utc
        dt = datetime.fromtimestamp(epoch, zone).astimezone(zone)
        now = datetime.fromtimestamp(self.clock(), zone).astimezone(zone)
        day = "today" if dt.date() == now.date() else (
            "tomorrow" if dt.date() == (now + timedelta(days=1)).date() else dt.strftime("%b %d"))
        label = f"{dt.strftime('%I:%M %p').lstrip('0')} {day}"
        return f"{label} ({zone_name}, UTC{dt.strftime('%z')})" if zone_name else label

    @staticmethod
    def _label(t: dict) -> str:
        a = t["action"]
        text = t.get("reason") or a["args"].get("message") or a["args"].get("request") or a["name"]
        return str(text)[:60]

    def _needs_confirm(self, t: dict) -> bool:
        a = t["action"]
        if a["type"] == "prompt":
            return bool(self._prop("confirm_prompt_actions", True))
        if a["type"] != "tool":
            return False
        names = [a["name"].lower()]
        if a["name"] == "execute_command":
            command_name = str(a.get("args", {}).get("command_name", ""))
            command = self.wingman.commands.get(command_name)
            if command is None:
                return True  # an unavailable command's effects are unknown
            for action in getattr(command, "actions", None) or []:
                if any(getattr(action, key, None) is not None
                       for key in ("keyboard", "mouse", "joystick", "write", "skill_action")):
                    return True
            names.append(command_name.lower())
            return any(w in n for w in self._confirm_words() for n in names)
        if any(w in n for w in self._confirm_words() for n in names):
            return True
        safe_tools = str(self._prop("unconfirmed_tools", "", allow_empty=True))
        return a["name"] not in {n.strip() for n in safe_tools.split(",") if n.strip()}

    def _new_id(self) -> str:
        pool = string.ascii_letters + string.digits
        while True:
            tid = "".join(random.choice(pool) for _ in range(7))
            if tid not in self.timers:
                return tid

    # ------------------------------------------------------------ tools
    @tool(description="Get the current real-world date and time from this PC. Use the PC's local timezone unless the user specifies another.")
    async def get_current_time(self, time_zone: Optional[str] = None) -> dict:
        """Args:
            time_zone: Optional IANA name such as America/Los_Angeles, UTC, or a UTC offset like +05:30.
        """
        try:
            zone = _time_zone(time_zone) if time_zone is not None else None
        except ValueError as error:
            return {"error": str(error)}
        now = datetime.fromtimestamp(self.clock(), zone).astimezone(zone)
        return {"now": now.isoformat(timespec="seconds"),
                "time_zone": now.tzname() if time_zone is None else time_zone.strip()}

    @tool(description="Set a timer to run an action after a delay (seconds) or at a clock time. "
          "Give exactly one of delay or at_time ('20:00', '8:00 PM' or ISO 8601). "
          "Use at_time for clock times and pass time_zone only if the user specifies one. "
          "function_name is a tool or command name, 'remind_me' (arguments {\"message\": ...}) or "
          "'prompt' (arguments {\"request\": ...}) to run a stored request later. "
          f"Supports loops. Optional alert_sound: {SOUND_OPTIONS}. Use silent to mute routine alerts.")
    async def set_timer(
        self,
        function_name: str,
        function_arguments_json: str = "{}",
        delay: Optional[float] = None,
        at_time: Optional[str] = None,
        is_loop: bool = False,
        loop_counts: int = -1,
        silent: bool = False,
        time_zone: Optional[str] = None,
        alert_sound: Optional[str] = None,
        reason: Optional[str] = None,
    ) -> str:
        """
        Args:
            function_name: Tool/command to run, 'remind_me' or 'prompt'.
            function_arguments_json: Arguments as a JSON object.
            delay: Delay in seconds (use this or at_time).
            at_time: Clock time such as '20:00', '8:00 PM' or ISO 8601. Defaults to the PC's timezone.
            is_loop: Whether the timer repeats every delay seconds.
            loop_counts: Number of runs for a loop (-1 for infinite).
            silent: Mute routine timer audio. Confirmation and failure notices still apply.
            time_zone: Optional IANA name such as America/Los_Angeles, UTC, or a UTC offset like +05:30.
            alert_sound: Optional voice, chime, beeps or red-alert. Default is voice.
            reason: Optional reason for the alarm or scheduled action, in the user's words.
        """
        if (delay is None) == (not at_time):
            return "Error: give exactly one of delay or at_time."
        try:
            zone = _time_zone(time_zone) if time_zone is not None else None
            alert_sound, reason = alarm_preferences(alert_sound, reason)
        except ValueError as error:
            return f"Error: {error}"
        if time_zone is not None:
            time_zone = time_zone.strip()
        if "." in function_name:
            function_name = function_name.split(".")[1]
        if function_name in USER_ONLY_TOOLS:
            return "Error: confirmation and missed execution require a direct player request."
        if isinstance(function_arguments_json, dict):
            args = function_arguments_json
        elif not function_arguments_json:
            args = {}
        else:
            try:
                args = json.loads(function_arguments_json)
            except (json.JSONDecodeError, TypeError):
                return "Error: Invalid JSON in function_arguments_json."
        if not isinstance(args, dict):
            return "Error: function_arguments_json must be a JSON object."

        if function_name == REMIND:
            action = {"type": "reminder", "name": REMIND, "args": args}
        elif function_name == PROMPT:
            action = {"type": "prompt", "name": PROMPT, "args": args}
        else:
            if self.wingman.commands.get(function_name):
                args = {"command_name": function_name}
                function_name = "execute_command"
            elif not self.wingman.tools.has(function_name):
                return f"Error: Function '{function_name}' does not exist."
            action = {"type": "tool", "name": function_name, "args": args}

        now = self.clock()
        if at_time:
            try:
                local_now = datetime.fromtimestamp(now, zone).astimezone(zone)
                due_dt = parse_at_time(at_time, local_now, system_local=zone is None)
                if zone is not None and due_dt.astimezone(zone).utcoffset() != due_dt.utcoffset():
                    raise ValueError("The UTC offset does not match the requested timezone at that time.")
                if not time_zone and re.search(r"(?:Z|[+-]\d\d:\d\d)$", at_time.strip()):
                    offset = due_dt.strftime("%z")
                    time_zone = f"{offset[:3]}:{offset[3:]}"
            except (ValueError, OverflowError, OSError) as e:
                return f"Error: {e}"
            due = due_dt.timestamp()
            interval = max(1, int(delay)) if delay else 86400
            spoken = f"Set for {self._plain(due, time_zone)}."
        else:
            if not isinstance(delay, (int, float)) or not math.isfinite(delay) or delay <= 0:
                return "Error: Delay must be greater than 0."
            interval = max(1, int(delay))
            due = now + interval
            spoken = f"Set for {interval} seconds from now."
        if type(loop_counts) is not int or (loop_counts != -1 and loop_counts <= 0):
            return "Error: loop_counts must be -1 or a positive integer."
        timer = {"id": self._new_id(), "due": due, "interval": interval, "is_loop": bool(is_loop),
                 "loops": int(loop_counts), "silent": bool(silent), "action": action,
                 "created": now, "state": "pending"}
        if time_zone:
            timer["time_zone"] = time_zone
        if alert_sound is not None:
            timer["alert_sound"] = alert_sound
        if reason:
            timer["reason"] = reason
        with self._lock:
            if self._stopping:
                return "Error: timers are unloading."
            for other in self.timers.values():
                if (other["state"] == "pending" and other["action"] == action
                        and other.get("reason") == timer.get("reason")
                        and other["is_loop"] == bool(is_loop) and abs(other["due"] - due) < 60):
                    return (f"Error: an identical timer is already set for {self._plain(other['due'], other.get('time_zone'))} "
                            f"(id {other['id']}). Cancel it first if you want a new one.")
            self.timers[timer["id"]] = timer
            self._save()
        return f"Timer set with id {timer['id']}. {spoken}\n\n{await self.get_timer_status()}"

    async def _panel_reading(self) -> str:
        """Quiet, bounded display projection. No timer names or action data."""
        with self._lock:
            now = self.clock()
            pending = [t["due"] for t in self.timers.values() if t["state"] == "pending"]
            remaining = max(0, math.ceil(min(pending) - now)) if pending else None
            return json.dumps({"v": 1, "count": len(self.timers), "remaining_s": remaining},
                              separators=(",", ":"))

    @tool(description="List timers: pending, missed, awaiting confirmation, or confirmed and waiting for Wingman to finish answering. Keep IDs to yourself.")
    async def get_timer_status(self) -> list[dict]:
        """List timers with plain local times."""
        now = self.clock()
        out = []
        with self._lock:
            timers = [dict(t) for t in self.timers.values()]
        for t in timers:
            row = {"id": t["id"], "what": self._label(t), "state": t["state"],
                   "alert_sound": "silent" if t["silent"] else t.get("alert_sound", "voice"),
                   "is_loop": t["is_loop"],
                   "remaining_loops": (t["loops"] if t["loops"] > 0 else "infinite") if t["is_loop"] else "N/A"}
            if t["state"] == "pending":
                row["due"] = self._plain(t["due"], t.get("time_zone"))
                row["remaining_time_in_seconds"] = max(0, int(t["due"] - now))
            elif t["state"] == "missed":
                row["was_due"] = self._plain(t["due"], t.get("time_zone"))
            elif t["state"] == "awaiting":
                row["waiting_for"] = "the player to say confirm timer"
            elif t["state"] == "confirmed":
                row["waiting_for"] = "Wingman to finish answering before submitting the request"
            out.append(row)
        return out

    @tool(description="Cancel a pending, missed, awaiting or queued timer by its id.")
    async def cancel_timer(self, id: str) -> str:
        """
        Args:
            id: The id of the timer to cancel.
        """
        with self._lock:
            if not id or id not in self.timers:
                return f"Timer with id '{str(id)}' not found."
            self.timers.pop(id)
            self._save()
        return f"Timer with id {id} cancelled.\n\n{await self.get_timer_status()}"

    @tool(description=f"Change a timer's settings, including its alert sound ({SOUND_OPTIONS}) or reason.")
    async def change_timer_settings(
        self,
        id: str,
        delay: Optional[float] = None,
        is_loop: Optional[bool] = None,
        loops: Optional[int] = None,
        silent: Optional[bool] = None,
        alert_sound: Optional[str] = None,
        reason: Optional[str] = None,
    ) -> str:
        """
        Args:
            id: The id of the timer to change.
            delay: The new delay in seconds (restarts the countdown).
            is_loop: Whether the timer should loop.
            loops: Number of remaining loops (-1 for infinite).
            silent: Whether the timer should be silent.
            alert_sound: Choose voice, chime, beeps or red-alert; omit to keep the current sound.
            reason: New reason, or an empty string to remove it.
        """
        try:
            alert_sound, reason = alarm_preferences(alert_sound, reason)
        except ValueError as error:
            return f"Error: {error}"
        if delay is not None and (not isinstance(delay, (int, float)) or not math.isfinite(delay) or delay <= 0):
            return "Error: Delay must be greater than 0."
        if loops is not None and (type(loops) is not int or (loops != -1 and loops <= 0)):
            return "Error: loops must be -1 or a positive integer."
        with self._lock:
            t = self.timers.get(id) if id else None
            if not t:
                return f"Timer with id '{str(id)}' not found."
            if delay is not None:
                t["interval"] = max(1, int(delay))
                if t["state"] == "pending":
                    t["due"] = self.clock() + t["interval"]
            if is_loop is not None:
                t["is_loop"] = bool(is_loop)
            if loops is not None:
                t["loops"] = loops
            if silent is not None:
                t["silent"] = bool(silent)
            if alert_sound is not None:
                t["alert_sound"] = alert_sound
            if reason is not None:
                t["reason"] = reason
            self._save()
        return f"Timer with id '{id}' settings have been changed.\n\n{await self.get_timer_status()}"

    @tool(description="Show what action and stored-request timers would have done while Dry run actions was enabled.")
    async def get_dry_run_log(self) -> list[dict]:
        """List actions and stored requests recorded during a dry run."""
        return [dict(e) for e in self.dry_run_log]

    @tool(description="Remind the user with a message. Use as 'function_name' in 'set_timer' when the user says 'remind me to...'.")
    async def remind_me(self, message: str) -> str:
        """
        Args:
            message: The message to remind the user with.
        """
        return message or "This is your reminder, no message was given."

    @tool(description="Run a timer that came due while Wingman was closed, when the player asks for it.")
    async def run_missed_timer(self, id: str) -> str:
        """
        Args:
            id: The id of the missed timer.
        """
        with self._lock:
            t = self.timers.get(id) if id else None
            if not t or t["state"] != "missed":
                return f"No missed timer with id '{str(id)}'."
            if t["action"]["type"] == "prompt" and not self._prop("dry_run_key_presses", False):
                t["state"] = "confirmed"
                t["deadline"] = self.clock() + max(1, float(self._prop("confirm_window_seconds", 60)))
                self._save()
                return "Missed request queued until Wingman finishes answering; you can still cancel it."
        token = self._user_response.set("run_missed_timer")
        try:
            executed = await self._execute(t, self.clock())
        finally:
            self._user_response.reset(token)
        return _TIMER_REPLIES["run_missed_timer"][0] if executed else "That timer is no longer available."

    @tool(description="Confirm a timer that is waiting to press keys or run a stored request, when the player says 'confirm timer'.")
    async def confirm_timer(self, id: str = "") -> str:
        """
        Args:
            id: The timer id; may be left empty when exactly one timer is waiting.
        """
        now = self.clock()
        with self._lock:
            waiting = [t for t in self.timers.values() if t["state"] == "awaiting"]
            t = self.timers.get(id) if id else (waiting[0] if len(waiting) == 1 else None)
            if not t or t["state"] != "awaiting":
                return "No timer is waiting for confirmation."
            expired = now >= t["deadline"]
            if not expired and t["action"]["type"] == "prompt" and not self._prop("dry_run_key_presses", False):
                t["state"] = "confirmed"
                self._save()
                return "Stored request confirmed and queued until Wingman finishes answering; you can still cancel it."
        token = self._user_response.set("confirm_timer")
        try:
            if expired:
                await self._skip(t, now)
                return "That timer was not confirmed in time and was skipped."
            executed = await self._execute(t, now)
        finally:
            self._user_response.reset(token)
        return _TIMER_REPLIES["confirm_timer"][0] if executed else "That timer is no longer available."

    # ---------------------------------------------------------- engine
    async def tick(self) -> None:
        now = self.clock()
        with self._lock:
            ids = list(self.timers)
        for tid in ids:
            announce = False
            with self._lock:
                t = self.timers.get(tid)
                if self._stopping or t is None:
                    continue
                if t["state"] == "pending" and t["due"] <= now:
                    if self._needs_confirm(t):
                        t["state"] = "awaiting"
                        t["notified"] = True
                        t["deadline"] = now + max(1, float(self._prop("confirm_window_seconds", 60)))
                        self._save()
                        announce = True
                    elif t["action"]["type"] == "prompt":
                        t["state"] = "confirmed"
                        t["deadline"] = now + max(1, float(self._prop("confirm_window_seconds", 60)))
                        self._save()
                        if getattr(self.wingman.conversation, "user_busy", True):
                            continue
                    operation = "execute"
                elif t["state"] in {"awaiting", "confirmed"} and now >= t["deadline"]:
                    operation = "skip"
                elif t["state"] == "confirmed":
                    if getattr(self.wingman.conversation, "user_busy", True):
                        continue
                    operation = "execute"
                else:
                    continue
            if announce:
                what = "run its stored request" if t["action"]["type"] == "prompt" else f"use {t['action']['name']}"
                await self._announce_alarm(t, f"Timer {self._label(t)} wants to {what}. Say confirm timer to do it.")
            elif operation == "execute":
                await self._execute(t, now)
            else:
                await self._skip(t, now)

    def _advance(self, t: dict, now: float) -> None:
        if not t["is_loop"] or t["loops"] == 1:
            self.timers.pop(t["id"], None)
        else:
            t["due"] = now + t["interval"]
            t["state"] = "pending"
            t["announced"] = False
            t.pop("notified", None)
            t.pop("deadline", None)
            if t["loops"] > 0:
                t["loops"] -= 1
        self._save()

    async def _skip(self, t: dict, now: float) -> None:
        with self._lock:
            if self.timers.get(t["id"]) is not t or t["state"] not in {"awaiting", "confirmed"} or now < t["deadline"]:
                return
            reason = "could not start before its confirmation expired" if t["state"] == "confirmed" else "was not confirmed"
            self._advance(t, now)
        await self._say(f"Timer {self._label(t)} {reason} and was skipped.")

    async def _execute(self, t: dict, now: float) -> bool:
        # Advance first so a failing action can never re-fire every tick.
        with self._lock:
            if (self._stopping or self.timers.get(t["id"]) is not t
                    or (t["state"] == "pending" and t["due"] > now)
                    or (t["state"] == "confirmed" and (now >= t["deadline"]
                        or getattr(self.wingman.conversation, "user_busy", True)))):
                return False
            a = dict(t["action"])
            silent = t["silent"]
            cue = not t.get("notified", False)
            notice = dict(t)
            due = t["due"]
            dry = (bool(self._prop("dry_run_key_presses", False))
                   and (a["type"] == "prompt" or (a["type"] == "tool" and self._needs_confirm(t))))
            self._advance(t, now)  # claim before any external await; uncertain effects are never retried
        try:
            if dry:
                self.dry_run_log.append({"timer_id": t["id"], "tool": a["name"], "arguments": a["args"],
                                         "due": due, "actual": now, "reason": "dry_run_not_sent"})
                description = "run stored request" if a["type"] == "prompt" else "pressed"
                await self._say(f"Dry run: would have {description} {self._label(t)}")
                return True
            if a["type"] == "reminder":
                if not silent:
                    message = a["args"].get("message") or notice.get("reason")
                    text = "Your timer is up."
                    if message:
                        text += f" Reminder: {message}"
                    if notice.get("reason") and notice["reason"] != message:
                        text += f" Reason: {notice['reason']}"
                    await self._announce_alarm(notice, text, cue=cue)
            elif a["type"] == "prompt":
                await self._run_prompt(str(a["args"].get("request", "")), notice, cue=cue)
            else:
                # Unconfirmed tools can speak inside invoke(). Play a selected
                # sound first. Confirmation already played it for protected tools.
                if cue and not silent and notice.get("alert_sound") in SOUNDS:
                    if not await self._play_cue(notice["alert_sound"]):
                        notice["alert_sound"] = "voice"
                    else:
                        cue = False
                    if self._stopping:
                        self.log.info("Timer tool skipped during shutdown.")
                        return False
                owner = self._user_response.get()
                binding = _timer_call(self.wingman, owner, completed=False) if owner else None
                result = await self.wingman.tools.invoke(a["name"], a["args"])
                if _handled_audio(a["name"], result):
                    if binding:
                        self._audio_turn = (owner, binding, time.monotonic_ns())
                    return True
                response = getattr(result, "response", None)
                if not silent:
                    outcome = (await self._summarize(a, str(response)) if response else
                               f"{self._label(notice)} ran, but it returned no outcome.")
                    if response and notice.get("reason"):
                        outcome += f" Reason: {notice['reason']}"
                    await self._announce_alarm(notice, outcome, cue=cue)
        except Exception as e:
            self.log.error(f"Timer action failed: {e}", server_only=True)
            if a["type"] == "tool":
                await self._announce_alarm(notice, f"Timer {self._label(notice)} could not verify the action outcome.", cue=cue)
        return True

    async def _run_prompt(self, request: str, timer: dict, *, cue: bool) -> None:
        port = self._prop("core_api_port", 49111)
        if type(port) is not int or not 1 <= port <= 65535 or not request.strip():
            await self._say("Stored request was not submitted: set a valid Core API port and a nonempty request.")
            return
        submitted = False
        try:
            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False,
                                         follow_redirects=False, timeout=10) as client:
                profiles = await client.get("/configs")
                profiles.raise_for_status()
                profile = profiles.json()["current_config_dir"]["name"]
                config = await client.get("/config", params={"config_name": profile})
                config.raise_for_status()
                name = self.wingman.name
                if not name or name not in config.json()["config"]["wingmen"]:
                    raise ValueError("The active Core profile does not contain this Wingman.")
                submitted = True  # any failure after this point may have reached Core
                response = await client.post("/send-text-to-wingman", data={"text": request, "wingman_name": name})
                response.raise_for_status()
            if not timer["silent"]:
                text = "Stored request submitted to Wingman. Its assistant turn has not been verified complete."
                if timer.get("reason"):
                    text += f" Reason: {timer['reason']}"
                await self._announce_alarm(timer, text, cue=cue)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            notice = ("Stored request outcome is unknown; it will not be retried automatically." if submitted else
                      "Stored request was not submitted: the configured Core API or Wingman profile is unavailable.")
            self.log.error(notice, server_only=True)
            if notice not in self.gaps:
                self.gaps.append(notice)
            await self._say(notice)

    async def _summarize(self, action: dict, response: str) -> str:
        try:
            summary = await self.wingman.ai.generate(
                f'Timed "{action["name"]}" with "{action["args"]}" was executed. Create a small '
                f"summary of what was executed, by meaning, not as a function call. "
                f"Write it in {self.wingman.language.name}.\nThe function response:\n```\n{response}\n```",
                auto_shorten=True,
            )
            return summary or response
        except Exception:
            return response
