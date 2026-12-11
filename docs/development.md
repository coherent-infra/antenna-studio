# Developer guide

How the documentation site and the Windows installer are built. To set up, run the tests and add an
antenna, see `CONTRIBUTING.md`.

## Documentation site

The site at [coherent-infra.github.io/antenna-studio](https://coherent-infra.github.io/antenna-studio/)
is built from `docs/` with [Zensical](https://zensical.org) (configured in `mkdocs.yml`, which it
reads) and published by the `Docs` workflow (`.github/workflows/docs.yml`) on every push to `main` that
changes it. Pull requests build it in strict mode, so a broken link or anchor fails the check.

Some pages come from the code, so they cannot drift from it: the command reference
(`docs/cli.md`) and the antenna pages (`docs/antennas/`). After changing a command, an antenna,
its synthesis docstring, its tuner or its verification record, write them again:

```bash
python scripts/gen_docs.py            # pages; drawings only where missing
python scripts/gen_docs.py --images   # also redraw every antenna drawing
```

A test fails while a generated page is out of date. To preview the site:

```bash
pip install -e ".[docs]"
zensical serve                        # http://127.0.0.1:8000
```

## Windows installer

The installer is built with [Briefcase](https://briefcase.readthedocs.io/) from the settings under
`[tool.briefcase]` in `pyproject.toml`; `packaging/windows/README.md` explains how to build it,
what it contains and how to sign it. It bundles the `gui`, `aedt` and `ai` extras, so when they
change, change the installer's `requires` list too (a test checks they are equal).

## Python package

The source distribution holds only `src`, `tests`, `docs`, `README.md`, `LICENSE`, `CHANGELOG.md`
and `pyproject.toml` (the allow-list in `pyproject.toml`): a new top-level file or folder that
the package needs goes on that list.
