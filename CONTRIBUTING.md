# Contributing

Thanks for helping improve PyBlood.

## Development Setup
- Python 3.10+ (3.12+ recommended for development)
- Optional for live extension tests: MSVC Build Tools on Windows, or `clang`/`cc` on POSIX
- Optional for full Blood compilation tests: `blood` (`anomalyco/blood`) installed via [BloodUp](https://github.com/TargetZero1/bloodup)

Run checks before opening a pull request:
```sh
python -m unittest discover -s tests -v
ruff check src tests
ruff format --check src tests
```

## Conventions
- Keep `src/pyblood/` pure Python with stdlib-first dependencies (`tomli` only on Python 3.10).
- Keep source files focused and under 500 lines.
- Write unit tests for header parsing, codegen, wheel tagging, and CLI paths.
- Keep commit messages lowercase, imperative, and concise.
- Use plain technical writing with no promotional fluff.
