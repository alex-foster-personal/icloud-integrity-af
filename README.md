# icloud-integrity-af

Measures how much CPU the iCloud Drive daemons (`bird` and `fileproviderd`) use on a Mac, and can keep them at background priority. It is for Mac users who see those processes running hot, often with very large numbers of files in iCloud Drive, and want a number before and after they change something.

Started Mon 14 Sep 2026 as a private tool. This public copy was cleaned up and published, with a fresh history, on Wed 23 Dec 2026.

![The watcher measures how hard the iCloud sync programs are working: first a quiet Mac, then the same Mac with a stand-in program named bird kept busy, which raises an alert.](docs/demo.svg)

## Requirements

- macOS
- Python 3.9 or later, standard library only (`python3 --version`)

## Install

```
git clone https://github.com/alex-foster-personal/icloud-integrity-af.git
cd icloud-integrity-af
mkdir -p ~/.config/icloud-integrity-af
cp config.example.ini ~/.config/icloud-integrity-af/config.ini
```

That is enough for the watcher. To also run the throttle on a timer:

```
./install.sh
```

This copies two Python files to `~/Library/Application Support/io.github.alex-foster-personal.icloud-integrity-af/` and loads a LaunchAgent of the same name. It does not need `sudo`.

## Use

Measure now, with iCloud Drive left as it is:

```
python3 icloud_churn_watch.py --no-gate
```

After deciding to turn iCloud Drive off, start this first. It waits for Drive to be off, then measures:

```
python3 icloud_churn_watch.py
```

Before turning Drive off in System Settings, check that uploads have finished and read what macOS says will happen to the files on this Mac.

Output ends with one verdict line, which is also appended to the watch log:

```
[CLEAN] drive=off samples=20 peak=4.0% mean=1.2% alert>20%
```

(Illustrative numbers.)

| Exit code | Meaning |
|--:|:--|
| 0 | CLEAN: no sample was above `alert_percent` |
| 1 | ALERT: at least one sample was above it |
| 2 | Bad arguments or config |
| 3 | INCONCLUSIVE: Drive stayed on or was back on at the end, neither daemon was running, a check failed, or you interrupted it |

Run the throttle once by hand, or undo it:

```
python3 icloud_throttle.py
python3 icloud_throttle.py --restore
```

Use `--config PATH` or `ICLOUD_INTEGRITY_AF_CONFIG` to keep the config somewhere else. The settings are explained in `config.example.ini`.

## How it works

- **Watcher.** Reads the iCloud Drive flag from the `MobileMeAccounts` preferences. It checks the flag again after measuring. It reads the CPU time of your own `bird` and `fileproviderd` processes from `ps` at each interval. The percentage is CPU seconds used divided by seconds elapsed, both daemons added together, so 100% is one core. A daemon that restarted is counted from zero.
- **Throttle.** Runs `taskpolicy -b` on the same processes. That setting belongs to a process, so a restart or reboot loses it, which is why the LaunchAgent applies it again every `every_seconds`. It logs when the set of process ids changes, and every time `taskpolicy` fails.

The throttle is a stopgap. It lowers the priority of the work but does not reduce it. If the cause is a very large tree of small files, such as source checkouts or `node_modules`, moving that out of iCloud Drive is the thing to try.

While measuring, avoid scripts or commands that walk iCloud folders or run `brctl`, since asking iCloud for information can itself create work for `bird`.

## Test

```
python3 -m unittest discover -s tests -v
```

The tests do not touch the iCloud daemons. The priority test uses a child process that it starts itself.

## Uninstall

```
./uninstall.sh
rm -r ~/.config/icloud-integrity-af ~/Library/Logs/io.github.alex-foster-personal.icloud-integrity-af
```

The first command removes the LaunchAgent and lifts background priority. The second also removes your config and logs.

## Known gaps

- The tests do not run `install.sh`, `uninstall.sh` or `launchd`, and do not apply `taskpolicy` to the real daemons. After installing, check the throttle log and the `.err` file beside it.
- The iCloud Drive check relies on an undocumented Apple preference, and the tests use made-up copies of it. An entry without an `Enabled` flag is read as off. If there is no iCloud Drive entry, the result is INCONCLUSIVE; `--no-gate` measures without the check.
- `fileproviderd` also serves other cloud storage apps, so its CPU time is not all iCloud.
- CPU used by a process that exits between two samples is not counted.
- Only the current user's processes are measured and throttled.
- The LaunchAgent uses the `python3` found at install time. Run `./install.sh` again if that Python moves.

## Licence

Apache-2.0, see `LICENSE`. Copyright 2026 Alex Foster.
