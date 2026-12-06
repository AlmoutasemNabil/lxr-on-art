#!/usr/bin/env bash
# Records immutable project commits plus uncommitted state. Does not commit.
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/art-common.sh"
art_arc_check
[[ -e .repo/manifest.xml ]] || art_arc_die 'No repo checkout found.'
stamp=$(date -u +%Y%m%dT%H%M%SZ)
record_dir="$ART_ARC_WORK/results/${ART_ARC_LABEL}-source-${stamp}-$$"
mkdir -p "$record_dir"
repo manifest -r -o "$record_dir/manifest.xml"

# The upstream manifest uses fetch=".." relative to its own Google URL. A
# standalone manifest on disk needs an absolute fetch URL to replay correctly.
python3 - "$record_dir/manifest.xml" <<'PY'
import sys
import xml.etree.ElementTree as ET
path = sys.argv[1]
tree = ET.parse(path)
for remote in tree.getroot().findall('remote'):
    if remote.get('name') == 'aosp' and remote.get('fetch') == '..':
        remote.set('fetch', 'https://android.googlesource.com')
tree.write(path, encoding='utf-8', xml_declaration=True)
PY
# Keep scans serial and persist their verified Git stat-cache entries. A Docker
# restart can change virtiofs inode numbers without changing file contents.
# Disabling optional locks makes status discard its refreshed cache, forcing the
# following diff to reread those files. Index refresh does not stage changes.
GIT_OPTIONAL_LOCKS=1 repo status -j1 > "$record_dir/status.txt"
GIT_OPTIONAL_LOCKS=1 repo diff -j1 > "$record_dir/changes.diff"
python3 - "$record_dir" <<'PY'
from datetime import datetime, timezone
import hashlib, json
from pathlib import Path
import sys
record = Path(sys.argv[1])
(record / 'source-checks-complete.json').write_text(json.dumps({
    'completed_utc': datetime.now(timezone.utc).isoformat(),
    'status_exit_code': 0, 'diff_exit_code': 0,
    'sha256': {name: hashlib.sha256((record / name).read_bytes()).hexdigest()
               for name in ['manifest.xml', 'status.txt', 'changes.diff']},
}, indent=2) + '\n')
PY
# Exact tool identity is mandatory; its human-readable version is supplementary
# and may fail on a shallow checkout with no reachable version tag.
git -C .repo/repo rev-parse HEAD > "$record_dir/repo-head.txt"
sha256sum "$(command -v repo)" > "$record_dir/repo-launcher-sha256.txt"
if ! repo version > "$record_dir/repo-version.txt" 2> "$record_dir/repo-version.stderr"; then
  printf 'Warning: repo version failed; exact tool commit and launcher hash are recorded.\n'
fi
git --version > "$record_dir/git-version.txt"
uname -a > "$record_dir/kernel.txt"
if [[ -f /opt/art-build-packages.tsv ]]; then
  cp /opt/art-build-packages.tsv "$record_dir/packages.tsv"
fi
if [[ -f /opt/git-repo-revision ]]; then
  cp /opt/git-repo-revision "$record_dir/repo-revision.txt"
fi
printf 'Source record: %s\n' "$record_dir"
printf 'Local changes are recorded separately; untracked file contents are not part of the manifest.\n'
