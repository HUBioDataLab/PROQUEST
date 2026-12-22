import os
import shutil
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSET_DIR = ROOT / "backend" / "asset"
SOURCE_DB = ASSET_DIR / "protein_index2.db"
TARGET_ZIP = ASSET_DIR / "protein_index2.zip"

if not SOURCE_DB.exists():
    raise FileNotFoundError(f"Database file not found: {SOURCE_DB}")

with sqlite3.connect(SOURCE_DB) as conn:
    tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    if not tables:
        raise RuntimeError("The database does not contain any tables.")

shutil.make_archive(str(TARGET_ZIP.with_suffix("")), "zip", str(ASSET_DIR), SOURCE_DB.name)
print(f"Created archive: {TARGET_ZIP}")
