# Wingman Enhanced Timers

Ask the [Wingman AI](https://www.wingman-ai.com) voice assistant to set a reminder, repeat an alarm or run a request later. Your timers survive a restart.

**[Download Enhanced Timers](https://github.com/Fowlplaychiken/wingman-enhanced-timers/releases/latest)** · [Settings and troubleshooting](docs/usage.md)

![Two active timer examples](assets/timer-quicklook.svg)

## Install

1. Under **Assets**, download the ZIP whose name starts with `enhanced_timers-`. Finish or cancel any stock timers first. They won’t transfer.
2. Quit Wingman completely. Extract the `enhanced_timers` folder into Wingman’s `custom_skills` folder. On Windows, open `%APPDATA%\ShipBit\WingmanAI\custom_skills`.
3. Reopen Wingman. In your assistant’s skills, disable **Timer**, then enable **Enhanced Timers**. They share command names.

## Try saying

- “In ten minutes, remind me to check the refinery.”
- “Set a 20-minute alarm with a chime for dinner.”
- “Every fifteen minutes, remind me to check my fuel.”
- “List my timers.”
- “Cancel the refinery timer.”

Wingman announces missed timers when it reopens. Say **“Run missed timer”** or cancel the timer.

Wingman asks before running input commands and, by default, scheduled requests. Say **“Confirm timer”** only when you want the action to run.

## Optional tablet display

Enable [Wingman Navigation](https://github.com/Fowlplaychiken/SC-VerseMFD-Wingman-Module) for the same assistant and turn on **Tablet controls**. VerseMFD shows the next countdown and total saved timers. Timer names and requests stay private.
