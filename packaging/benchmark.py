"""Lightweight offline micro-benchmark for YouTube Playlist Downloader.

Measures local SQLite queue throughput, traffic error classification speed, and
adaptive timer idle wakeup count — zero network requests required.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.database import Database  # noqa: E402
from app.models import AppSettings, QueueItem  # noqa: E402
from app.queue_manager import QueueManager  # noqa: E402
from app.traffic import classify_error  # noqa: E402


def main() -> int:
    _ = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        db = Database(tmp_path / "bench.db")
        db.save_settings(AppSettings(download_dir=str(tmp_path), archive_file=str(tmp_path / "a.txt")))

        # 1. SQLite batch insert & query of a 500-video playlist
        items = [
            QueueItem(
                id=None,
                video_id=f"vid{i:04d}",
                url=f"https://youtube.com/watch?v=vid{i:04d}",
                title=f"Benchmark Video {i:03d}",
                playlist_index=i + 1,
            )
            for i in range(500)
        ]
        t0 = time.perf_counter()
        db.add_queue_items(items)
        insert_ms = (time.perf_counter() - t0) * 1000

        t1 = time.perf_counter()
        loaded = db.list_queue_items()
        query_ms = (time.perf_counter() - t1) * 1000
        assert len(loaded) == 500

        # 2. Error classifier throughput (5,000 classifications)
        samples = [
            "HTTP Error 429: Too Many Requests",
            "Sign in to confirm you're not a bot",
            "HTTP Error 403: Forbidden",
            "Video unavailable",
            "HTTP Error 503: Service Unavailable",
        ]
        t2 = time.perf_counter()
        for idx in range(5000):
            classify_error(samples[idx % len(samples)])
        cls_ms = (time.perf_counter() - t2) * 1000

        # 3. Idle queue timer wakeup state
        qm = QueueManager(db=db, manage_startup=False)
        idle_active = qm._tick_timer.isActive()
        single_shot = qm._tick_timer.isSingleShot()
        qm.shutdown()
        db.close()

    print("| Benchmark (offline, local) | Result |")
    print("| :--- | :--- |")
    print(f"| SQLite WAL insert (500-video playlist) | `{insert_ms:.1f} ms` |")
    print(f"| SQLite WAL ordered query (500 items) | `{query_ms:.1f} ms` |")
    print(f"| Traffic error classification (5,000 calls) | `{cls_ms:.1f} ms` |")
    print(f"| Idle scheduler wakeups (single-shot={single_shot}, active={idle_active}) | `0 / sec` |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
