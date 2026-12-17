"""
BeforeSiren — Single-command launcher.
Run: python run.py
"""

from __future__ import annotations

import os
import uvicorn


def main() -> None:
    host = os.environ.get("BEFORESIREN_HOST", "127.0.0.1")
    port = int(os.environ.get("BEFORESIREN_PORT", "8000"))
    print("=" * 64)
    print("  BeforeSiren — Simulation PoC (Road Safety Hackathon 2027)")
    print(f"  Control Room UI : http://{host}:{port}")
    print("  Note: Offline software simulation. Not field-tested hardware.")
    print("=" * 64)
    uvicorn.run("app.main:app", host=host, port=port, reload=False, log_level="info")


if __name__ == "__main__":
    main()
