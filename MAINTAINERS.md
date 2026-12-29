# Maintainers & Governance

## Current Maintainer

| Role | Handle | Responsibilities |
| :--- | :--- | :--- |
| Project Lead & Maintainer | [@shreevv](https://github.com/shreevv) | Architecture, releases, security triage, PR review |

## Decision Process

- **Minor fixes & docs:** Merged once CI (lint, tests, coverage, docs build) passes and changes respect the project guidelines in [CONTRIBUTING.md](CONTRIBUTING.md).
- **Behavioral / download-engine changes:** Must preserve strict single-request safety (`concurrent_fragment_downloads = 1`), offline-first privacy, and backward-compatible SQLite migrations.
- **UI changes:** Should align with the Obsidian Precision design system in [docs/architecture.md](docs/architecture.md) and include updated screenshots when visuals change materially.
- **Releases:** Tagged semantically (`vMAJOR.MINOR.PATCH`) on `main` and built automatically via `.github/workflows/release.yml` with SHA-256 checksums and SPDX SBOM.
