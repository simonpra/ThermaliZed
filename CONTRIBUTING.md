# Contributing to ThermaliZed

Bug reports, hardware test results and pull requests are welcome. For a large change, open an issue first.

Please follow the [code of conduct](CODE_OF_CONDUCT.md). Report security problems as described in [SECURITY.md](SECURITY.md), not in a public issue.

## Setup

You need Python 3.12 or newer with Tkinter.

```bash
git clone https://github.com/simonpra/ThermaliZed.git
cd ThermaliZed
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-mac.txt
```

Use `requirements-win.txt` on Windows and `requirements.txt` on Linux. More detail is in [dev/README.md](dev/README.md).

## Run

No camera is needed:

```bash
python main.py --simulate
```

## Test

Point `THERMALIZED_DATA_DIR` at a temporary folder so the tests do not use your own files.

```bash
THERMALIZED_DATA_DIR="$(mktemp -d)" python -m unittest discover -s tests -v
pip install ruff==0.17.8
ruff check .
```

In PowerShell, set the variable with `$env:THERMALIZED_DATA_DIR = Join-Path $env:TEMP thermalized-tests`.

## Pull requests

- Keep each pull request to one change.
- Add or update tests for behaviour changes.
- Add a line under `[Unreleased]` in [CHANGELOG.md](CHANGELOG.md) if users will notice the change.
- Say what you tested, and on which system. Say if you tested with a real camera.

CI runs lint and the tests on Linux, Windows and macOS.

## Plugins

A new feature often fits in a plugin. See the [plugin guide](docs/PLUGIN.md).

## License

ThermaliZed is under the [MIT license](LICENSE). Your contributions are released under the same license.
