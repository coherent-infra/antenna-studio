# Developer guide

How to add an antenna, run AEDT integration tests and cut a release.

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

1. Set `__version__` in `src/antenna_studio/__init__.py` (for example `0.2.0`), and in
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

The source distribution holds only `src`, `tests`, `docs`, `README.md`, `LICENSE`,
`CHANGELOG.md` and `pyproject.toml` (the allow-list in `pyproject.toml`). The README is shown on
PyPI as it was at release, so its links are full GitHub URLs.
