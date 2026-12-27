# Security Policy

## Reporting a Vulnerability

If you discover a security or privacy issue in **YouTube Playlist Downloader**, please open a private security advisory on GitHub or report it responsibly before disclosing publicly.

## Security & Privacy Model

- **100% offline desktop app:** No login system, no backend server, no analytics, and no telemetry.
- **No password storage:** Optional browser cookies are passed directly to `yt-dlp` on your machine when requested. Your YouTube password is never requested or stored.
- **Local data protection:** `data/`, `downloader.db`, `archive.txt`, `cookies.txt`, logs, and downloaded media are excluded via `.gitignore` so personal history is never committed.
- **Safe subprocess execution:** FFmpeg commands pass argument arrays (`shell=False`) with bounded timeouts and no untrusted shell interpolation.
- **Responsible use:** Intended only for videos you own or are authorized to download. Does not circumvent DRM or access controls.
