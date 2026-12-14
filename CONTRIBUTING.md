# Contributing

Search existing issues before opening a new one. For major changes, discuss the scope in an issue first.

## Pull requests

Keep changes focused, explain the problem and resulting behavior, and verify that all checks pass before pushing:

```sh
python3 -m unittest discover -s tests -p 'test_*.py'
```

Add regression tests in `tests/` for any behavior or protocol change.

## Commit conventions

This repository uses [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `perf:`, `docs:`, `test:`, `chore:`, `ci:`) to drive automated `semantic-release` versioning.
