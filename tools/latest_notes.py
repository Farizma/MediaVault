"""The notes a GitHub release is published with: the install text and this version's own section of RELEASE_NOTES.md
(which keeps every version), then the installer's checksum.   python tools/latest_notes.py <out file> <setup.exe>"""
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from utils.components import note_sections  # noqa: E402
from version import VERSION  # noqa: E402


def latest(text: str, version: str) -> str:
    number = version.split("-")[0]                    # 2.1.0-beta.7 is described under 2.1.0
    notes = note_sections(text).get(number)
    if not notes:
        raise SystemExit(f"RELEASE_NOTES.md has no section for {number}")
    return f"{text.split('### ', 1)[0].strip()}\n\n### {number}\n{notes}\n"


if __name__ == "__main__":
    out, setup = Path(sys.argv[1]), Path(sys.argv[2])
    digest = hashlib.sha256(setup.read_bytes()).hexdigest()
    out.write_text(f"{latest((ROOT / 'RELEASE_NOTES.md').read_text(encoding='utf-8'), VERSION)}\nSHA-256 of {setup.name}: `{digest}`\n",
                   encoding="utf-8")
