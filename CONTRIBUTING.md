# Contributing

Thank you for your interest in improving **YouTube Playlist Downloader**!

## Development Setup

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe main.py
```

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Guidelines

1. **Preserve strict single-request safety:** Do not introduce aggressive concurrent scraping or bypass YouTube access controls/DRM.
2. **Keep it offline-first:** No telemetry, cloud services, or credential storage.
3. **Follow the design system:** Keep UI changes aligned with the Obsidian Precision tokens in [docs/architecture.md](docs/architecture.md) and use crisp vector icons from `app/ui/icons.py`.
4. **Never commit local data or build artifacts:** Ensure `data/`, `.venv/`, `build/`, `dist/`, cookies, and logs stay ignored.
5. **Add tests** for any new download, recovery, persistence, or UI behavior.

## Pull Requests

- Keep PRs focused and well-scoped.
- Describe what changed, why, and how you tested it.
- Include screenshots for UI changes.
