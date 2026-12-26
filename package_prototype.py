"""Package a local testing copy without user data or OAuth secrets."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parent
archive = root / "dist" / "musiccluster-prototype.zip"
excluded_names = {".venv", "__pycache__", ".pytest_cache"}
excluded_files = {"musiccluster-prototype.zip", "youtube_token.json", ".env"}

archive.parent.mkdir(parents=True, exist_ok=True)
with ZipFile(archive, "w", ZIP_DEFLATED) as package:
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if any(part in excluded_names for part in relative.parts):
            continue
        if (path.name in excluded_files or path.name.startswith("client_secret")
                or path.suffix in {".sqlite3", ".db"}):
            continue
        package.write(path, Path("musiccluster") / relative)
print(archive)
