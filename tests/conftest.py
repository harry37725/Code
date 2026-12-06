import os
import tempfile
from pathlib import Path


os.environ.setdefault(
    "FORGE_DB_PATH",
    str(Path(tempfile.gettempdir()) / f"forge-tests-{os.getpid()}.sqlite3"),
)
os.environ.setdefault("AUTO_APPROVE", "true")
