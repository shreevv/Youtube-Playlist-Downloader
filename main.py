"""Convenience launcher script for python main.py and PyInstaller entry."""

from app.main import main

if __name__ == "__main__":
    raise SystemExit(main())
