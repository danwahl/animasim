#!/usr/bin/env bash
# Patch a CARLA source checkout so the cook produces an asset path our manifest resolves
# at spawn time. Run once before building the cooker image; idempotent.
#
#   bash platforms/carla/patch_carla_import.sh [path/to/carla]
set -euo pipefail

CARLA="${1:-$HOME/carla}"
TARGET="$CARLA/Util/BuildTools/Import.py"

if [ ! -f "$TARGET" ]; then
    echo "not found: $TARGET" >&2
    exit 1
fi

python3 - <<EOF
import re
import sys
from pathlib import Path

target = Path("$TARGET")
src = target.read_text()
new = re.sub(
    r'("StaticMeshImportData":\s*\{[^}]*?"bCombineMeshes":\s*)0',
    r'\g<1>1',
    src,
    flags=re.DOTALL,
)
if new == src:
    if '"bCombineMeshes": 1' in src:
        print("already patched")
        sys.exit(0)
    print("patch pattern not found — Import.py may have changed upstream", file=sys.stderr)
    sys.exit(1)
target.write_text(new)
print("patched", target)
EOF
