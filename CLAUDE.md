# Notes for coding agents

- Test: `python3 -m unittest discover -s tests -v`.
- Do not run `install.sh` or `uninstall.sh`, or change the priority of the real daemons, unless the user asks.
- Python 3.9 or later, standard library only.
- A check that fails must report INCONCLUSIVE (exit 3), never CLEAN.
- Every setting lives in the config file and is required. Add new ones to `config.example.ini`.
- Tests may only signal or re-prioritise processes they started.
