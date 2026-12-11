# Developer guide

How to add an antenna, run AEDT integration tests, build the Windows installer and cut a release.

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

One-time setup: in the repository's **Settings > Pages**, set **Source** to **GitHub Actions**.

## Windows installer

The installer is built with [Briefcase](https://briefcase.readthedocs.io/) from the settings under
`[tool.briefcase]` in `pyproject.toml`; `packaging/windows/README.md` explains how to build it,
what it contains and how to sign it. It bundles the `gui`, `aedt` and `ai` extras, so when they
change, change the installer's `requires` list too (a test checks they are equal).

## Releasing

Releases go to [PyPI](https://pypi.org/p/antenna-studio) from the `Release` workflow
(`.github/workflows/release.yml`). It uses trusted publishing: PyPI trusts that workflow, so no
token is stored in the repository or in GitHub secrets.

### One-time setup

1. On [pypi.org](https://pypi.org/manage/account/publishing/) and on
   [test.pypi.org](https://test.pypi.org/manage/account/publishing/), add a *pending publisher*:
   project `antenna-studio`, owner `coherent-infra`, repository `antenna-studio`, workflow
   `release.yml`, environment `pypi` (on PyPI) or `testpypi` (on TestPyPI).
2. In the GitHub repository's **Settings > Environments**, create `pypi` and `testpypi`. Adding a
   required reviewer to `pypi` means every release waits for an approval before it uploads.

### Each release

1. Set `__version__` in `src/antenna_studio/__init__.py` (for example `0.2.0`) and the same
   `version` under `[tool.briefcase]` in `pyproject.toml` (a test checks they match), and in
   `CHANGELOG.md` rename `[Unreleased]` to that version with the date.
2. Run the checks (`pre-commit run --all-files`, `mypy`, `pytest`) and commit.
3. Dry run: **Actions > Release > Run workflow** builds the packages, checks them, installs the
   wheel on its own, and uploads to TestPyPI. Try it in a fresh environment:

   ```bash
   pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ antenna-studio
   antenna-studio --version
   ```

4. Release: push a tag named after the version.

   ```bash
   git tag v0.2.0
   git push origin v0.2.0
   ```

   The workflow stops if the tag and `__version__` differ, then builds, checks and uploads to
   PyPI. A version can be uploaded to PyPI only once, so a mistake needs a new version number.

   It also builds the Windows installer and attaches it to the tag's GitHub release (creating
   the release, with generated notes, if it does not exist yet). The dry run keeps the installer
   as a workflow artifact instead.

The source distribution holds only `src`, `tests`, `docs`, `README.md`, `LICENSE`,
`CHANGELOG.md` and `pyproject.toml` (the allow-list in `pyproject.toml`). The README is shown on
PyPI as it was at release, so its links are full GitHub URLs.
