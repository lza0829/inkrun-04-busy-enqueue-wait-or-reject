from __future__ import annotations
import os
from pathlib import Path

PROJECT_NAME = "印程"
DB_PATH = Path(os.environ.get("INKRUN_DB", "data/inkrun.db"))
