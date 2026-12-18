"""
Build the OTA update package (firmware + Web UI) locally, like .github/workflows/build.yaml.

    pip install markdown
    cd code; pio run -e esp32s3-eth; cd ..
    python tools/update-package/build-update-zip.py [--env esp32s3-eth] [--out DIR]

Works on a temporary copy, the repository is not modified. Variables are only replaced in
text files: running "sed -i" over all files damages the images on Windows (CR bytes get lost).
"""
import argparse
import gzip
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEXT = {".html", ".css", ".js", ".map", ".svg", ".txt", ".json", ".xml"}
COMPRESS = {".html", ".css", ".js", ".map", ".svg", ".jpg", ".png"}
SKIP = {"edit_config_template.html", ".gitignore"}

parser = argparse.ArgumentParser()
parser.add_argument("--env", default="esp32s3-eth")
parser.add_argument("--out", type=Path, default=REPO / "code" / ".pio" / "build")
args = parser.parse_args()

firmware = REPO / "code" / ".pio" / "build" / args.env / "firmware.bin"
# Written by the firmware build, so Web UI and firmware get the same version
version = (REPO / "sd-card" / "html" / "version.txt").read_text(encoding="utf-8").split("\n")
commit = version[1].strip()
if commit.encode() not in firmware.read_bytes():
    sys.exit(f"version.txt ({commit}) does not belong to {firmware}, build the firmware again")

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    for folder in ("param-docs", "sd-card/html", "tools/parameter-tooltip-generator"):
        shutil.copytree(REPO / folder, tmp / folder)
    subprocess.run([sys.executable, "generate-param-doc-tooltips.py"], check=True,
                   cwd=tmp / "tools/parameter-tooltip-generator")

    html = tmp / "sd-card" / "html"
    files = {"firmware.bin": firmware.read_bytes()}
    for path in sorted(html.rglob("*")):
        name = path.relative_to(html).as_posix()
        if not path.is_file() or name in SKIP:
            continue
        if path.suffix == ".gz" and path.with_suffix("").exists():
            continue  # gets created from the uncompressed file
        data = path.read_bytes()
        if path.suffix in TEXT:
            data = data.replace(b"$COMMIT_HASH", commit.encode())
            missing = set(re.findall(rb"<td>(\$TOOLTIP_\w+)</td>", data))
            if missing:
                sys.exit(f"{name}: no documentation page for {missing}")
        else:
            original = REPO / "sd-card" / "html" / name
            if original.exists() and original.read_bytes() != data:
                sys.exit(f"{name}: binary file was modified")
        if path.suffix in COMPRESS:
            name, data = name + ".gz", gzip.compress(data, 9, mtime=0)
        files["html/" + name] = data

branch = re.search(r": (\S+) \(", version[0])
label = branch.group(1).replace("/", "_") if branch else args.env
args.out.mkdir(parents=True, exist_ok=True)
target = args.out / f"AI-on-the-edge-device__update__{label}_({commit}).zip"
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
    for name, data in files.items():
        archive.writestr(name, data)

print(f"{target} ({len(files)} files, {os.path.getsize(target)} bytes)")
