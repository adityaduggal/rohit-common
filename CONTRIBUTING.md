# Contributing to rohit-common

The rules are shared by all our apps and live in [ai-coding](https://github.com/adityaduggal/ai-coding). This page names them. It does not copy them.

## Branches and pull requests

- Every change starts with a GitHub issue.
- Branch from `version-13` as `<type>/<issue#>-<slug>`. Never commit to `version-13`.
- Open a draft pull request. It links the issue, gives the test evidence and ticks the doc impact box. The owner merges it with squash.
- Steps: [gh-workflow.md](https://github.com/adityaduggal/ai-coding/blob/master/rules/gh-workflow.md).

## Commits

Conventional Commits with the issue number: `<type>: <subject> (#<issue>)`. See [GIT-STANDARDS.md](https://github.com/adityaduggal/ai-coding/blob/master/standards/GIT-STANDARDS.md).

A file is formatted in full the first time you touch it, in its own `style:` commit before the change.

## Releases

`version-13` is the default branch and the released code. Each merge of a `feat`, `fix`, `perf` or `revert` pull request makes a tag `v13.x.y` and a release page (`.github/workflows/release.yml`). A breaking change raises the minor number, because the major number is the Frappe major. The app reads its version from the latest tag (`rohit_common/app_version.py`), so no file holds the number of a release. The hotfix branch model is not in use yet (adityaduggal/ai-coding#63).

## Local setup

1. Use a Frappe and ERPNext `version-13` bench, and clone this app into `apps/`.
2. Copy `.env.example` to `.env` and fill it in.
3. Run `pre-commit install`.
4. Run the environment check: `python3 <ai-coding>/scripts/check-env.py`.

## Docs

Start at the [docs index](docs/index.md). After you add, move or rename a page, run `python3 <ai-coding>/scripts/docs-index.py`.
