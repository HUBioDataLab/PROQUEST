import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSET_DIR = ROOT / "backend" / "asset"
SOURCE_FILE = ASSET_DIR / "protein_embeddings_2.ann"
TARGET_FILE = ASSET_DIR / "protein_embeddings_2.zip"

if not SOURCE_FILE.exists():
    raise FileNotFoundError(f"Source file not found: {SOURCE_FILE}")

with zipfile.ZipFile(TARGET_FILE, "w", compression=zipfile.ZIP_DEFLATED) as archive:
    archive.write(SOURCE_FILE, arcname=SOURCE_FILE.name)

print(f"Created archive: {TARGET_FILE}")
