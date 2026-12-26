import json
import shutil
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parent
extension = root / "extension"
archive = root / "dist" / "musiccluster-chromium.zip"
archive.parent.mkdir(parents=True, exist_ok=True)
with ZipFile(archive, "w", ZIP_DEFLATED) as package:
    for path in sorted(extension.rglob("*")):
        if path.is_file():
            package.write(path, path.relative_to(extension))

# Zen uses Firefox's WebExtensions implementation. Firefox MV3 uses
# background.scripts; Chrome uses background.service_worker.
zen = root / "dist" / "zen"
if zen.exists():
    shutil.rmtree(zen)
zen.mkdir(parents=True)
for path in extension.iterdir():
    if path.is_file() and path.name != "manifest.json":
        shutil.copy2(path, zen / path.name)
manifest = json.loads((extension / "manifest.json").read_text())
manifest["background"] = {"scripts": ["background.js"]}
manifest["browser_specific_settings"] = {
    "gecko": {"id": "musiccluster@local.dev"}
}
(zen / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
zen_archive = root / "dist" / "musiccluster-zen.xpi"
with ZipFile(zen_archive, "w", ZIP_DEFLATED) as package:
    for path in sorted(zen.iterdir()):
        if path.is_file():
            package.write(path, path.name)
print(f"Chromium: {archive}")
print(f"Zen folder: {zen}")
print(f"Zen package: {zen_archive}")
