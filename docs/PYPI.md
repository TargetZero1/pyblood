# PyPI Publish Checklist

Runbook for publishing PyBlood (`TargetZero1/pyblood`) to TestPyPI and PyPI. Release artifacts are built locally with `scripts/build-release.ps1` and verified before upload.

## 1. Pre-flight verification

- [ ] Working tree is clean on `main` and matches the target version in `pyproject.toml`, `src/pyblood/__init__.py`, and `src/pyblood/wheel.py`.
- [ ] Run static checks:
  ```sh
  uvx ruff check src tests
  uvx ruff format --check src tests
  ```
- [ ] Run full test suite (including live native C11 `abi3` compile and import tests):
  ```sh
  PYTHONPATH=src python -m unittest discover -s tests -v
  ```
- [ ] Build local release artifacts and run the privacy path-leak scan:
  ```powershell
  powershell -ExecutionPolicy Bypass -File scripts\build-release.ps1
  ```
- [ ] Validate PyPI metadata and long description rendering:
  ```sh
  uvx twine check release\v1.0.0\pyblood-1.0.0-py3-none-any.whl release\v1.0.0\pyblood-1.0.0.tar.gz
  ```
- [ ] Confirm `CHANGELOG.md`, `docs/ROADMAP.md`, and `README.md` match the release version, artifact byte sizes, and latest tested upstream Blood release.
- [ ] Confirm `SHA256SUMS.txt` matches the GitHub Release assets byte for byte.

## 2. TestPyPI dry run

Create a scoped TestPyPI API token (never store tokens in the repo or commit history):

```sh
uvx twine upload --repository testpypi release\v1.0.0\pyblood-1.0.0-py3-none-any.whl release\v1.0.0\pyblood-1.0.0.tar.gz
```

Verify installation inside a fresh virtual environment:

```sh
python -m venv .tmp-verify
.tmp-verify\Scripts\python -m pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ pyblood==1.0.0
.tmp-verify\Scripts\pyblood --version
.tmp-verify\Scripts\pyblood doctor
.tmp-verify\Scripts\pyblood init smoke_ext --dir .tmp-verify\smoke_ext --with-ci
.tmp-verify\Scripts\pyblood ci-template --name smoke_ext --free-threaded
```

Delete `.tmp-verify` once the smoke check passes.

## 3. Publish to PyPI

PyBlood currently ships from local verified builds while GitHub Actions billing stays locked (no automatic push/PR workflow files in this repo).

Upload the exact verified files from `release/v1.0.0/`:

```sh
uvx twine upload release\v1.0.0\pyblood-1.0.0-py3-none-any.whl release\v1.0.0\pyblood-1.0.0.tar.gz
```

If GitHub Actions billing is later enabled for this repository, configure PyPI **Trusted Publishing (OIDC)** restricted to the `TargetZero1/pyblood` repo, `release` environment, and a manual `workflow_dispatch` publish workflow.

## 4. Post-publish smoke test

```sh
python -m venv .tmp-pypi
.tmp-pypi\Scripts\python -m pip install pyblood==1.0.0
.tmp-pypi\Scripts\pyblood --version
.tmp-pypi\Scripts\pyblood doctor --json
```

Verify the project page on `https://pypi.org/project/pyblood/` renders `README.md`, license (`MIT`), `Requires-Python: >=3.10`, and project URLs cleanly.

## 5. Compatibility contract (`1.x`)

- **CLI & config:** `[tool.pyblood]` keys, `pyblood` subcommands, and `build-backend = "pyblood"` stay backward compatible across `1.x`.
- **ABI safety:** generated C11 shims keep Blood's unwinding trap firewall enabled by default (`BloodTrapError`), release `Py_buffer` views on every exit path, validate scalar ranges and `bool` bytes (`0`/`1`), and isolate symbols via `--rt-prefix`.
- **Upstream Blood tracking:** Blood itself is pre-alpha; breaking upstream header or linker changes are handled in minor `1.x` releases without dropping the PEP 517/660 backend contract.

## 6. Rollback / yank

Never delete a published version that downstream builds may pin. If a regression ships:

1. Yank the bad version on PyPI (with a short reason linking the GitHub issue).
2. Fix forward with a patch release (`1.0.1`), re-run Section 1, and publish.
3. Update `README.md`, `CHANGELOG.md`, and the GitHub Release notes.
