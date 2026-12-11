# Configuration

Settings come from four places; a later one wins:

1. built-in defaults;
2. `config.toml` in your user configuration folder;
3. `ANTENNA_STUDIO_*` environment variables;
4. command-line options, such as `--no-gui`, `--out` or `--conductor`.

The desktop app's Settings page writes the same `config.toml`.

## The configuration file

| System | Location |
|---|---|
| Windows | `%LOCALAPPDATA%\antenna-studio\config.toml` |
| Linux | `~/.config/antenna-studio/config.toml` |

`--config <file>` uses another file for one command. An example:

```toml
[aedt]
version = "2024.2"
non_graphical = true

[projects]
dir = "D:/antenna-runs"
min_free_gb = 5

[materials]
conductor = "copper"

[assistant]
provider = "gemini"
```

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `aedt.version` | newest installed | AEDT version to use, e.g. `2024.2`; `antenna-studio doctor` lists what is installed |
| `aedt.root` | found automatically | folder containing `ansysedt`, for installations discovery cannot find (e.g. shared cluster trees) |
| `aedt.student` | either | `true` to use only the Student edition, `false` to refuse it |
| `aedt.non_graphical` | `false` | run AEDT without its window (servers, clusters); runs then close AEDT when they finish |
| `projects.dir` | `~/AntennaStudio/projects` | where projects, results and reports go |
| `projects.min_free_gb` | `3` | refuse to start a run when the disk has less free space than this |
| `reports.open_browser` | `true` | open the HTML report when a run ends |
| `materials.conductor` | `pec` | metal of every conductor: `pec` (lossless), `copper`, `silver`, `gold`, `aluminium`, `brass`, or a conductivity in S/m; see [Materials](materials.md) |
| `materials.dispersive` | `false` | board εr and tan δ follow frequency (Djordjevic–Sarkar) instead of staying constant |
| `updates.check` | `true` | the desktop app asks GitHub at start whether a newer version is out (it sends nothing about you); see [Download](download.md) |
| `assistant.provider` | `anthropic` | `anthropic`, `openai`, `gemini` or `openai-compatible` |
| `assistant.model` | the provider's default | model id |
| `assistant.base_url` | none | endpoint address, for `openai-compatible` |

## Environment variables

Every setting has an environment variable: `ANTENNA_STUDIO_`, then the section and the name in
capitals, joined by two underscores.

```bash
ANTENNA_STUDIO_AEDT__VERSION=2024.2
ANTENNA_STUDIO_AEDT__NON_GRAPHICAL=true
ANTENNA_STUDIO_PROJECTS__DIR=/scratch/antenna-runs
```

They suit clusters and CI, where a job sets its own values without a file.

## API keys

The assistant's API keys are not settings. Save one with
`antenna-studio assistant set-key --provider <name>` (it goes in the operating system's keychain),
or set the provider's own variable, such as `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` or
`GEMINI_API_KEY`. See [AI design assistant](assistant.md).
