# 09 — CLI & TUI Tools

## CLI principles (clig.dev)
- `tool <noun> <verb>` or `tool <verb>` consistently; `--help` on everything; `--version`.
- Human output by default, `--json` for machines; stdout for data, stderr for logs/progress.
- Meaningful exit codes (0 ok, 1 error, 2 usage); non-interactive when not a TTY; respect `NO_COLOR`.
- Config precedence: flags > env vars > project config file > user config (`$XDG_CONFIG_HOME/tool/`) > defaults.
- Never print secrets; read them from env or a keychain.

## Go (Cobra / urfave/cli / Kong)
```
mytool/
├── main.go                       # calls cmd.Execute()
├── cmd/                          # one file per command: root.go, init.go, deploy.go
├── internal/
│   ├── app/                      # business logic (no flag parsing here → testable)
│   ├── config/
│   └── ui/                       # output formatting, tables, spinners
├── completions/  man/            # generated
└── .goreleaser.yaml              # cross-compile, checksums, signing, Homebrew/Scoop/deb
```

## Rust (clap)
```
mytool/
├── src/
│   ├── main.rs                   # parse → dispatch → map errors to exit codes
│   ├── cli.rs                    # #[derive(Parser)] definitions
│   ├── commands/{init.rs,run.rs}
│   └── lib.rs                    # core logic, used by tests
├── tests/cli.rs                  # assert_cmd + insta snapshots
└── dist-workspace.toml           # cargo-dist releases (or release-plz)
```

## Python (Typer / Click)
```
mytool/
├── pyproject.toml                # [project.scripts] mytool = "mytool.cli:app"
├── src/mytool/{cli.py,commands/,core/}
└── tests/                        # CliRunner
```
Distribute via `uv tool install` / `pipx`.

## Node/TypeScript (commander / oclif / citty)
```
mytool/
├── package.json                  # "bin": { "mytool": "./dist/cli.js" }
├── src/{cli.ts,commands/,core/}
└── test/
```

## TUI (full-screen terminal apps)
Use the **Elm architecture** (model → update → view) that most TUI frameworks share.
```
mytui/                           # Go + Bubble Tea example
├── main.go
├── internal/
│   ├── tui/
│   │   ├── app.go                # root model: Init / Update / View, routes between screens
│   │   ├── screens/{list.go,detail.go,settings.go}
│   │   ├── components/           # reusable: table, input, statusbar (Bubbles)
│   │   ├── styles.go             # Lip Gloss theme (respect terminal colors)
│   │   └── keys.go               # keymap + help text
│   ├── core/                     # logic independent of the TUI (also usable from a CLI)
│   └── data/
```
Equivalents: Rust **Ratatui** (`app.rs`, `ui.rs`, `event.rs`, `tui.rs`), Python **Textual** (`App`, `Screen`s, `.tcss` styles), Node **Ink** (React components).

**Production must-haves:** handle resize and Ctrl-C cleanly (restore terminal), work in 80×24, keyboard help screen, a non-TUI mode for scripting, snapshot tests of rendered frames, signed releases with checksums.
