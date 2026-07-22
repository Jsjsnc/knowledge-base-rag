# Security Policy

## Supported version

Security fixes are applied to the latest commit on `main` and, after the first public tag, the latest release only.
This portfolio project does not promise long-term support for older tags.

## Reporting a vulnerability

Do not include API keys, passwords, JWTs, private documents, personal data, or working exploit payloads in a public
issue. After the repository is published, use GitHub Private Vulnerability Reporting when available. If it is not
enabled, open a minimal public issue asking the maintainer for a private contact channel without disclosing details.

Useful reports include:

- affected commit or release;
- component and endpoint involved;
- safe reproduction steps using synthetic data;
- expected and actual security boundary;
- impact assessment and a suggested mitigation, if known.

The maintainer will acknowledge a complete private report when available, reproduce it with non-sensitive data,
prepare a fix and regression test, and publish an advisory when the impact warrants one. Response times are
best-effort because this is an individual portfolio project.

## Security boundaries

Pay particular attention to:

- authentication, JWT validation, role and document permission bypass;
- file signature validation, archive expansion, parser denial of service, and unsafe filenames;
- SSRF, redirect validation, DNS rebinding, and non-public address access in webpage ingestion;
- SQL injection, prompt injection, citation forgery, and cross-user cache leakage;
- secrets in logs, screenshots, evaluation artifacts, Docker images, or Git history;
- dependency vulnerabilities in Python, npm, Docker base images, PostgreSQL, and Redis.

## Secret response

If a secret is exposed, removing it from the latest commit is not enough. Revoke or rotate it first, invalidate related
JWTs or passwords, check provider and application logs, then remove it from Git history if necessary. Never commit a
real `.env`; only `.env.example` belongs in the repository.
