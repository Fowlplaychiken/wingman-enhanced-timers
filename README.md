# Wingman Enhanced Timers

Reminders that survive a Wingman restart, spoken alarms, and scheduled assistant requests, all inside ordinary Wingman. No Core changes or separate service.

**[Download Enhanced Timers](https://github.com/Fowlplaychiken/wingman-enhanced-timers/releases/latest)**

## Get started

1. Download the skill ZIP from [Releases](https://github.com/Fowlplaychiken/wingman-enhanced-timers/releases).
2. Fully quit Wingman. Extract the `enhanced_timers` folder into `%APPDATA%\ShipBit\WingmanAI\custom_skills`.
3. Reopen Wingman. For your assistant, disable the stock **Timer** and enable **Enhanced Timers**. Use only one; they share tool names.
4. Try **“In ten minutes, remind me to check the refinery.”** Then ask **“List my timers.”**

Requires Wingman AI 3.2.14 or later and its public v3 skills API. Existing stock timers cannot be imported because stock Wingman keeps them only in memory; finish or cancel those before switching. Keep the previous skill version for rollback.

## Optional VerseMFD display

Use [Wingman Navigation](https://github.com/Fowlplaychiken/SC-VerseMFD-Wingman-Module) 0.1.7 or later on the same pilot. Turn on **Tablet controls** to see your next countdown and total saved timers, including missed reminders. The panel updates automatically. Names, IDs and scheduled requests stay private. You can use timers without VerseMFD.

## What you can say

- “In ten minutes, remind me to check the refinery.”
- “At 8 PM, remind me to leave.”
- “At 8 PM Pacific time, remind me to join the crew.”
- “Set a 20-minute alarm with the chime for dinner.”
- “Change the dinner alarm to red alert.”
- “Set a silent five-minute timer.”
- “What time is it here?” / “What time is it in Tokyo?”
- “Every fifteen minutes, remind me to check my fuel.”
- “In five minutes, ask the assistant to give me a one-sentence preflight checklist.”
- “List my timers.” / “Cancel the refinery timer.”

At expiry, Wingman says **“Alert, alert”** and announces your reminder and reason. Choose **chime**, **beeps**, or **red alert** for a short cue, **voice** for the default, or **silent** to mute routine audio. You can change a timer's sound or reason later; confirmation and failure notices still speak.

A scheduled tool reports its result. A scheduled assistant request asks for confirmation when due by default, then waits for Wingman to finish the current answer before submitting the request. The assistant answers through its normal conversation and tools.

**Enhanced Timers works with ordinary Wingman.** Reminders, alarms and scheduled
assistant replies need no other skill.

You can also schedule a tool your assistant already has. With Wailing Wilma
enabled and connected to the game, try “In five minutes, ask Wilma for a
landing check.” Say **“Confirm timer”** if prompted. Wilma uses the readings
available when the timer runs. If another skill speaks its own answer, Timers
skips the extra summary. Silent mode mutes Timers’ own routine announcements.
A scheduled skill can still speak.

Timers missed while Wingman was closed are announced and listed; they never run silently on startup. Ask to run or cancel one.

## When a timer acts

Reminders run when due. Commands that contain input, unfamiliar action tools and stored requests ask you to say **“confirm timer”** first. If several await confirmation, name the timer. The confirmation window defaults to 60 seconds; queued speech can reduce the time available, so ask for timer status if unsure. Unconfirmed timers are skipped and reported.

A confirmed stored request waits in a short queue while Wingman is answering. The existing confirmation window also covers that wait. You can cancel the queued request; if the window expires, it is skipped and reported. After a restart, it stays on hold until you ask to run it again.

A cancelled timer cannot be started from a stale worker snapshot. An action that has already begun may have an uncertain outcome; the skill does not automatically repeat it. A scheduled tool cannot confirm another timer or run a missed timer on your behalf.

Turn on **Dry run actions** to check a timer before letting it act. Set a short action or request timer, confirm it when asked, then say “show my dry-run log” to see what would have happened. Stored requests and actions requiring confirmation are recorded instead of run. Reminders and reviewed read-only tools still run.

To test scheduling and confirmation, turn on dry run and schedule the preflight
checklist above. Confirm when prompted, then ask for the dry-run log. No video
or game is needed. Testing how an optional skill reads a gameplay video
requires that skill's own test setup.

```mermaid
flowchart TD
    Due[Timer becomes due] --> Kind{Reminder?}
    Kind -- Yes --> Speak[Play chosen cue and announce reminder]
    Kind -- Action or request --> Need{Confirmation needed?}
    Need -- Yes --> Ask[Play chosen cue and ask you to confirm]
    Ask -- Confirmed --> Dry{Dry run applies?}
    Ask -- Not confirmed --> Skip[Skip and report]
    Need -- No --> Dry
    Dry -- Yes --> Record[Record what would happen]
    Dry -- No --> Request{Stored request?}
    Request -- No --> Run[Run action or submit request]
    Request -- Yes --> Wait[Wait for current answer to finish]
    Wait -- Ready in time --> Run
    Wait -- Confirmation expires --> Skip
    Missed[Timer missed while closed] --> Hold[Announce and keep on hold]
    Hold -- You ask to run it --> Dry
    Hold -- You cancel it --> Remove[Remove timer]
```

## Settings

| Setting | Default | Use |
|---|---|---|
| Timer file | automatic | Private JSON file scoped to your assistant name; optional explicit path. Keep private: it contains reminder/request text. |
| Tools allowed without confirmation | empty | Add exact names of harmless read-only tools available to your assistant. Other tools and input commands ask first. |
| Ask before stored requests | on | Confirmation before submitting a full assistant turn. |
| Core API port | `49111` | Change only if your Wingman uses another local port. Fixed loopback only; no external server. |
| Confirm window | 60 seconds | Time to confirm a due action. |
| Check interval | 2 seconds | How often timers are checked. |
| Dry run actions | off | Record stored requests and actions requiring confirmation instead of running them. |

Different assistant names get separate saved files. If you use the same assistant name in multiple profiles, set a distinct **Timer file** for each; the public skill API does not expose profile identity. The old unscoped `timers.json` is kept untouched; choose it explicitly only if you intend to reuse it.

Clock times use the timezone on the PC running Wingman. If you name another timezone, the skill uses that timezone for the request. “Noon” and “midnight” work. A clock time already passed in the selected timezone means tomorrow. The skill reports the resolved time and asks you to disambiguate a clock time that occurs twice when clocks change. Repeating clock-time alarms use a fixed 24-hour interval, so they can shift by an hour at a daylight-saving change.

## Diagnostics and limits

Ask to list timers to see pending, missed, awaiting-confirmation and confirmed-but-waiting states. Errors go to Wingman's skill log. Corrupt or unsupported timer data is retained as a `.bad` file and reported; no actions are inferred from it. Scheduled requests use the original local Core API, check the active profile, and are submitted once. A timeout after submission is reported as unknown and is not retried.

Based on the stock [Wingman Timer](https://github.com/ShipBit/wingman-ai/tree/main/skills/timer), under MIT. This optional module is independently maintained and does not modify Wingman Core.
