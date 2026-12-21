# Using Enhanced Timers

[Installation and first timer](../README.md) · [Report an issue](https://github.com/Fowlplaychiken/wingman-enhanced-timers/issues)

## Set a time or change an alarm

| To do this | Try saying |
| --- | --- |
| Set a local alarm | “At 8 PM, remind me to leave.” |
| Use a different time zone | “At 8 PM Pacific time, remind me to join the crew.” |
| Check the time | “What time is it in Tokyo?” |
| Change the sound | “Change the dinner alarm to red alert.” |
| Start a quiet countdown | “Set a silent five-minute timer.” |
| Schedule an assistant reply | “In five minutes, ask the assistant to give me a one-sentence preflight checklist.” |

Wingman uses your local time unless you name a time zone. You can say “noon” or “midnight.” If the time has passed, the alarm is set for tomorrow. Check the time Wingman reads back. It asks for clarification when clocks turn back and a time occurs twice. A repeating clock alarm runs every 24 hours, so it can shift by an hour when daylight saving time changes.

The default **voice** alarm says “Alert, alert” before the reminder. Choose **chime**, **beeps** or **red alert** for a short sound instead of that opening. You can change the reason or sound later. **Silent** mutes routine timer announcements. Confirmation prompts, failure notices and other skills can still speak.

## Schedule a request or tool

You can schedule an assistant reply or a tool your assistant already has. For example, if Wailing Wilma is enabled and connected to the game, say “In five minutes, ask Wilma for a landing check.” Wilma uses the readings available when the timer runs.

- **Before it runs**, listen for the action. Input commands, commands that call a skill, unfamiliar tools and stored requests ask first by default. Say **“Confirm timer”** and name the timer if several are waiting.
- **While Wingman is answering**, a confirmed request waits. The default 60-second window includes speech and queue time. You can cancel a waiting request. Wingman skips and reports an expired one.
- **After a restart**, ask “List my timers.” Pending timers continue. Missed timers and requests that were waiting for confirmation or submission stay on hold. Saying **“Run missed timer”** authorizes the selected timer to run. Cancel it if it’s no longer needed.

A scheduled tool can’t confirm or run a missed timer for you. Cancelling can’t undo an action that has already started. If the outcome is unknown, the skill won’t retry automatically. Check what happened before you try again.

### Try a dry run

1. Turn on **Dry run actions**.
2. Schedule the preflight checklist above, then confirm when prompted.
3. Say “Show my dry-run log.” Stored requests and actions that require confirmation appear in the log without running. Reminders and approved read-only tools still run.
4. Turn off **Dry run actions** when you’re ready to use those actions.

## Settings

| Setting | Default | When to change it |
| --- | --- | --- |
| Timer file | Automatic | Set separate file paths for assistants with the same name in different profiles. |
| Always confirm tool names containing | `key,press,hold,execute_keyboard,send_input` | Add comma-separated terms to require confirmation for matching names. |
| Reviewed tools allowed without confirmation | Empty | Add exact names of harmless read-only tools only. Input commands still require confirmation. |
| Ask before running stored requests | On | Leave on to review each scheduled assistant turn. |
| Wingman Core API port | `49111` | Change only if Wingman uses a different local port. |
| Confirm window | 60 seconds | Allow more time for speech or a queued request. |
| Check interval | 2 seconds | Adjust how often Wingman checks for due timers. |
| Dry run actions | Off | Preview stored requests and actions that require confirmation. |

## Troubleshooting

- **Two skills respond.** Disable the stock **Timer** skill. It shares tool names with Enhanced Timers.
- **An alarm is missing.** Say “List my timers.” Check whether it’s pending, missed, awaiting confirmation or queued. The tablet count includes missed timers, but only pending timers have a countdown.
- **A request didn’t run.** Check Wingman’s skill log, the active assistant and the local Core API port. A submission receipt means Wingman received the request. Check the conversation for the answer.
- **A timer file won’t load.** The skill keeps damaged or unsupported data in a `.bad` file. It won’t run actions from that file. Keep timer files and logs private. They may contain reminders and request text.
- **You’re upgrading.** Quit Wingman and back up the skill folder and timer file before replacing the skill. Keep the backup to restore the previous version. An older `timers.json` stays untouched unless you select it under **Timer file**.

Enhanced Timers uses Wingman’s public v3 skills API. It builds on the [stock Wingman Timer](https://github.com/ShipBit/wingman-ai/tree/main/skills/timer) under the [MIT license](../LICENSE).
