# Contributing to Agents Hub

*Tu peux écrire en français ou en anglais. — You can write in English or French.*

Thanks for wanting to help! Every contribution counts: a bug report, an idea, a typo fix or a new feature.

## Where to start

- **First time?** Pick an issue labeled [`good first issue`](https://github.com/marissa274/agents-hub/labels/good%20first%20issue). Leave a comment saying you're taking it, so nobody works on it twice.
- **Found a bug?** [Open an issue](https://github.com/marissa274/agents-hub/issues/new/choose) with the steps to reproduce it.
- **Have an idea or a question?** Start a [Discussion](https://github.com/marissa274/agents-hub/discussions).
- **Big change?** Open an issue first, so we can agree on the approach before you spend time on it.

## Set up the project

Requirements: macOS or Linux, Python 3.8+. No other dependency.

```sh
git clone https://github.com/<your-username>/agents-hub
cd agents-hub
python3 -m unittest discover tests
```

To try your changes with Claude Code or Codex, run `./install.sh`, then open the hub with `/hub` (Claude Code) or `$hub` (Codex).

## How the project is organized

| Folder | What's inside |
|---|---|
| `bin/server.py` | The local server (listens on `127.0.0.1` only) |
| `bin/log_event.py` | Records what the agents do (called by the hooks) |
| `bin/adapters/` | One file per tool. `codex.py` is the example to follow |
| `bin/install.py` | Installs the hooks, agents and skill without overwriting anything |
| `ui/index.html` | The whole dashboard (HTML, CSS, JavaScript in one file) |
| `agents/` | The 6 base agents |
| `tests/` | The tests, one file per module |

### Add a new tool (Cursor, Gemini CLI…)

Copy `bin/adapters/codex.py`, adapt it to how the tool writes its sessions, add it to `ADAPTERS` in `bin/adapters/__init__.py`, and add tests in `tests/`.

## Send your change

1. Fork the repository and create a branch: `git checkout -b fix-window-title`.
2. Make your change, with a test when possible.
3. Check that all tests pass: `python3 -m unittest discover tests`.
4. Open a pull request that explains **what** you changed and **why**. Screenshots are welcome for anything visible.

A few rules:

- Never commit the `logs/` or `backups/` folders: they contain personal data.
- Keep the project dependency-free (Python standard library only).
- Small pull requests are reviewed faster than big ones.

## License

By contributing, you agree that your contribution is published under the project's license, the [GNU AGPL v3.0](LICENSE).

## Be kind

Be respectful and patient with everyone. We all started somewhere, and questions are always welcome.
