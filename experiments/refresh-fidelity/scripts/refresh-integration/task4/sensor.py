"""Launch the pinned sensor with lab pages and optional validation-only timing."""

import os
from pathlib import Path
import shutil
import sys


PAGES = Path("/tmp/task4-pages")
if not PAGES.exists():
    shutil.copytree("/fixture/pages", PAGES)

launcher = "/tools/trace.py" if os.environ["TASK4_TRACE"] == "1" else "/app/start-snare"
os.execv(sys.executable, [sys.executable, "-m", "lab.supervisor", sys.executable, launcher,
         "--path", "/tmp", "--page-dir", str(PAGES), "--tanner", "tanner",
         "--port", "8000", "--host-ip", "0.0.0.0", "--no-dorks", "true", "--auto-update", "false"])
