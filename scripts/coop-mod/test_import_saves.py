#!/usr/bin/env python3
# Written with AI assistance (AI-assisted).
"""import_saves.py --force keeps every save it replaces. Run: python3 scripts/coop-mod/test_import_saves.py"""

import subprocess
import sys
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as tmp:
    src, dst = Path(tmp, "from/slot/bank0.bin"), Path(tmp, "to/slot/bank0.bin")
    for f in (src, dst):
        f.parent.mkdir(parents=True)
    dst.write_text("mod progress")
    for content in ("first import", "second import"):
        src.write_text(content)
        subprocess.run([sys.executable, Path(__file__).with_name("import_saves.py"), "--force", "--from-dir",
                        src.parents[1], "--to-dir", dst.parents[1]], check=True, stdout=subprocess.DEVNULL)
    assert dst.read_text() == "second import"
    assert dst.with_name("bank0.bin.bak").read_text() == "mod progress"
    assert dst.with_name("bank0.bin.bak2").read_text() == "first import"
print("ok")
