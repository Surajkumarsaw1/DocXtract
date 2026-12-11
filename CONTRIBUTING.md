# Contributing to DocXtract

Thanks for your interest. This is a personal project, so changes are reviewed
on a best-effort basis, but issues and pull requests are welcome.

## Reporting bugs and ideas

- For a **security issue**, do not open a public issue. Follow
  [SECURITY.md](SECURITY.md) (GitHub private vulnerability reporting).
- For a bug or feature idea, open an issue using the templates. Include what
  you expected, what happened, and the steps to reproduce.

## Development setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install --require-hashes -r requirements.lock   # reproducible pinned deps
pip install -r requirements-test.txt                # test-only deps
cp .env.example .env                                # fill in your own values
alembic upgrade head && python init_db.py
python wsgi.py        # API + frontend on :5000
python worker.py      # second terminal: process queued jobs
```

More detail, including free-tier setup notes, is in
[docs/setup.md](docs/setup.md).

## Running the tests

```bash
pytest
```

Please add or update tests for any behaviour you change.

## Dependencies

- `requirements.txt` is the human-edited list of direct dependencies (the
  version ranges).
- `requirements.lock` is the fully pinned, hashed lockfile used for builds and
  CI. If you change `requirements.txt`, regenerate the lock (see the header
  comment in `requirements.lock`) and commit both. CI fails if they drift.

## Pull requests

- Branch off `main` and open the PR against `main`.
- Keep each PR focused on one change.
- Make sure the tests pass and the `pip-audit` / lock-sync CI is green.
- Describe what changed and why in the PR description.

By contributing, you agree that your contributions are licensed under the same
licence as this project (GNU AGPL-3.0; see [LICENSE](LICENSE)).
