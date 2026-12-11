# Security Policy

## Reporting a vulnerability

Please report security issues privately rather than opening a public issue.

Use **GitHub's private vulnerability reporting** for this repository:
open the **Security** tab and choose **Report a vulnerability**
(https://github.com/Surajkumarsaw1/DocXtract/security/advisories/new).

Please include:

- a description of the issue and why you believe it is a security problem,
- the steps or a minimal proof of concept needed to reproduce it,
- the affected endpoint, file, or dependency if you know it, and
- any suggested fix or mitigation.

Please do **not** include real personal data, credentials, or secrets in a
report. A redacted example is enough.

## What to expect

This is a personal side project maintained by one person, so responses are
best-effort rather than on a fixed schedule. You can expect:

- an acknowledgement of a valid report,
- confirmation once the issue is understood, and
- a note when a fix has shipped.

Please give a reasonable window to fix an issue before any public disclosure.

## Scope

In scope: the application code in this repository (API, worker, extraction
client, CSV export, and frontend) and its dependencies.

Out of scope: the hosting platforms and third-party services the project runs
on, and issues that require access the project does not grant (for example,
already-compromised credentials). Report those to the relevant provider.

## Supported versions

The `main` branch is the only supported version. Fixes land there.

## How dependencies are handled

Dependencies are pinned in a hashed lockfile (`requirements.lock`) for
reproducible builds, and a CI workflow runs `pip-audit` on every dependency
change and on a weekly schedule, failing the build on a known CVE.
Dependabot alerts and security updates are also enabled for this repository.
