# Wingman Enhanced Timers

Ask the [Wingman AI](https://www.wingman-ai.com) voice assistant to set a reminder, repeat an alarm or run a request later. Your timers survive a restart.

**[Download Enhanced Timers](https://github.com/Fowlplaychiken/wingman-enhanced-timers/releases/latest)** · [Settings and troubleshooting](docs/usage.md)

![Two active timer examples](assets/timer-quicklook.svg)

## Install

**Using VerseMFD?** The [Windows panel setup](https://github.com/Fowlplaychiken/SC-VerseMFD-Wingman-Module#connect-the-panels) includes Enhanced Timers. If you used that ZIP, skip the separate download and finish any existing timers before switching timer skills in step 3.

1. Under **Assets**, download the ZIP whose name starts with `enhanced_timers-`. Finish or cancel any stock timers first. They won’t transfer.
2. Quit Wingman completely. Extract the `enhanced_timers` folder into Wingman’s `custom_skills` folder. On Windows, open `%APPDATA%\ShipBit\WingmanAI\custom_skills`.
3. Reopen Wingman. In your assistant’s skills, disable **Timer**, then enable **Enhanced Timers**. They share command names.

## Try saying

- “In ten minutes, remind me to check the refinery.”
- “Set a 20-minute alarm with a chime for dinner.”
- “Every fifteen minutes, remind me to check my fuel.”
- “List my timers.”
- “Cancel the refinery timer.”

Wingman announces missed timers when it reopens. Say **“Run missed timer”** or cancel the timer. If speech is unavailable, the notice stays pending for the next start. Missed actions wait for you.

Reconnecting a panel keeps the same countdown. If another program has locked the saved timers file, close that program and reopen Wingman. Your timers stay in place.

Wingman asks before running input commands and, by default, scheduled requests. Say **“Confirm timer”** only when you want the action to run.

## Optional tablet display

Enable **Wingman Navigation & Tablet Controls** on the same assistant as **Enhanced Timers**. Turn on **Tablet controls** and save. In **VerseMFD → Add-ons → Modules**, allow **Wingman Controls**. Ask Wingman **“Check tablet controls.”**

VerseMFD shows the next countdown and total saved timers. Timer names and requests stay private.
