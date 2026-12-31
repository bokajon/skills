# Daily run

Copy `scripts/backup.py` into `.safe-house/` in the home folder and schedule that copy, because a skill update can move the skill folder. Copy it again after an update of this skill. Use absolute paths. Pick a time when the computer is usually on. After setting it up, start the job once by hand, wait until it ends and check with `--status`. Tell the user the job's name, how to remove it, and that its first run shows a notification.

`--notify` belongs in the daily job only. The first run with it always shows a notification, so the start by hand is also its test: ask the user whether they saw it and whether a click opened the report. If they saw nothing, look for `The notification could not be shown` in the newest file in `.safe-house/log`.

## Windows (PowerShell)

`pythonw.exe` runs without a window. `StartWhenAvailable` catches up a run that was missed while the computer was off. The task runs only while the user is signed in, so git finds their saved sign-in.

```powershell
$python = (Get-Command pythonw.exe).Source
$action = New-ScheduledTaskAction -Execute $python -Argument '-I "<home folder>\.safe-house\backup.py" --notify'
$trigger = New-ScheduledTaskTrigger -Daily -At 12:30
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "safe-house" -Action $action -Trigger $trigger -Settings $settings
```

Start: `Start-ScheduledTask safe-house`. Remove: `Unregister-ScheduledTask safe-house`.

If `pythonw.exe` lies in a `WindowsApps` folder, it is only a store link. Use the `pythonw.exe` in the folder that `python -c "import sys; print(sys.base_prefix)"` prints instead.

The notification makes no sound and names Windows PowerShell as its sender, because nothing has to be installed that way. Focus assist (Do not disturb) hides it, it then waits in the notification center.

## macOS (not tested)

A LaunchAgent in the user's `Library/LaunchAgents` folder with `ProgramArguments` (python3, `-I`, the script, `--notify`) and `StartCalendarInterval`. It catches up after sleep, not after a shutdown. Folders such as Documents and Desktop may need a permission for Python. A click on the notification does not open the report there, so tell the user where `report.html` lies.

## Linux (not tested)

A systemd user timer with `OnCalendar=daily` and `Persistent=true`, which catches up missed runs. With cron, a run missed while the computer is off is skipped. The notification needs `notify-send` and the user's desktop session, which cron does not have. A click does not open the report.
