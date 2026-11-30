# Security Policy

## Supported Versions

TripGrid is a single-branch project. Security fixes go to `main` and are
released as the next commit. There are no maintained release branches.

| Version | Supported |
|---|---|
| `main` (latest) | Yes |

## Reporting a Vulnerability

**Do not open a public issue for a security vulnerability.** Public issues
are visible to everyone, including people who would exploit the flaw before
it is fixed.

Instead, report it privately by email to **bhavyupreti83@gmail.com** with:

- A description of the vulnerability and what it affects
- Steps to reproduce it, or a proof of concept
- The impact as you understand it (what an attacker could do with it)
- Any suggested fix, if you have one

You will get an acknowledgement within 72 hours. The fix will be developed
privately, then published to `main` with a note in the CHANGELOG. If you
want credit for the report, say so in the email and it will be included.

## Scope

In scope:

- The API server (`api/`), including job handling, the cache, and the SSE
  stream
- The engine (`engine/`), including the partition index, the storage layer,
  and the worker pool
- The ingest pipeline (`ingest/`), including the downloader and the manifest
- The web console (`web/`), including any stored or reflected cross-site
  scripting
- The CI workflows (`.github/workflows/`)

Out of scope:

- The NYC TLC dataset itself (public data, no credentials involved)
- The deployed Oracle instance's infrastructure (report that to Oracle)
- Social engineering or physical access

## What not to do

Do not run a vulnerability scan or a denial-of-service test against the
deployed instance, and do not access or modify data that is not yours. A
report that comes from testing against your own local clone is always
welcome; a report that comes from probing the live deployment is not.
