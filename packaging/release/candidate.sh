#!/bin/sh
set -eu

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$script_dir/../.." && pwd)
cd "$root"

mkdir -p "$root/.tmp"
work_dir=$(mktemp -d "$root/.tmp/qiju-candidate.XXXXXX")
staging="$work_dir/staging"
dist_dir="$work_dir/dist"
actual_dir="$work_dir/actual"
mkdir -p "$staging" "$dist_dir" "$actual_dir"

copy_file() {
  rel=$1
  dest_rel=${2:-$1}
  case "$rel" in
    src/qiju/backends.py|src/qiju/collaborate.py|src/qiju/encryption.py|src/qiju/schedule.py|src/qiju/sync.py)
      return 0
      ;;
  esac
  src="$root/$rel"
  dest="$staging/$dest_rel"
  dest_parent=$(dirname -- "$dest_rel")

  [ -f "$src" ] || {
    printf '%s\n' "missing product file: $rel" >&2
    exit 1
  }
  mkdir -p "$staging/$dest_parent"
  cp -p "$src" "$dest"
}

for rel in \
  README.md \
  README.zh.md \
  LICENSE \
  NOTICE \
  pyproject.toml \
  setup.py \
  MANIFEST.in \
  .claude-plugin/marketplace.json \
  plugins/qiju/.claude-plugin/plugin.json \
  plugins/qiju/plugin.json \
  plugins/qiju/bin/qiju
do
  copy_file "$rel"
done

for rel in src/qiju/*.py src/qiju/config/*.json; do
  copy_file "$rel"
done

skill_count=0
for rel in skills/qiju-*/SKILL.md; do
  copy_file "$rel"
  copy_file "$rel" "src/qiju/skills/${rel#skills/}"
  skill_count=$((skill_count + 1))
done
[ "$skill_count" -gt 0 ] || {
  printf '%s\n' "no skills/qiju-*/SKILL.md files found" >&2
  exit 1
}

plugin_skill_count=0
for rel in plugins/qiju/skills/*/SKILL.md; do
  copy_file "$rel"
  plugin_skill_count=$((plugin_skill_count + 1))
done
[ "$plugin_skill_count" -gt 0 ] || {
  printf '%s\n' "no plugins/qiju/skills/*/SKILL.md files found" >&2
  exit 1
}

(cd "$staging" && uv build --out-dir "$work_dir/raw")
cp "$work_dir"/raw/*.whl "$dist_dir/"
uv run --no-project --python 3.12 python packaging/release/verify_dist.py "$dist_dir" "$work_dir"/raw/*.tar.gz

set -- "$dist_dir"/*.whl
[ "$#" -eq 1 ] && [ -f "$1" ] || {
  printf '%s\n' "expected exactly one wheel in $dist_dir" >&2
  exit 1
}
wheel=$1

set -- "$dist_dir"/*.tar.gz
[ "$#" -eq 1 ] && [ -f "$1" ] || {
  printf '%s\n' "expected exactly one sdist in $dist_dir" >&2
  exit 1
}
sdist=$1

inspect_archive() {
  kind=$1
  archive=$2
  actual=$3

  uv run --no-project --python 3.12 python - "$kind" "$archive" "$actual" <<'PY'
import sys
import tarfile
import zipfile
from pathlib import Path

kind, archive, output = sys.argv[1:4]

if kind == "wheel":
    with zipfile.ZipFile(archive) as zf:
        names = [info.filename for info in zf.infolist() if not info.is_dir()]
        sources = {
            f"qiju/skills/{name}/SKILL.md": Path("skills", name, "SKILL.md")
            for name in ("qiju-log", "qiju-search", "qiju-review")
        }
        sources.update({
            member: Path("src", member) for member in names
            if Path(member).parent == Path("qiju") and member.endswith(".py")
        })
        for member, source in sources.items():
            if member not in names or not source.is_file() or zf.read(member) != source.read_bytes():
                raise SystemExit(f"wheel content differs from {source}: {member}")
elif kind == "sdist":
    with tarfile.open(archive) as tf:
        names = [member.name for member in tf if not member.isdir()]
else:
    raise SystemExit(f"unknown archive kind: {kind}")

normalized = []
for name in names:
    if name.startswith("./"):
        name = name[2:]
    normalized.append(name)

with open(output, "w", encoding="utf-8", newline="\n") as fh:
    for name in sorted(normalized):
        fh.write(name + "\n")
PY
}

wheel_expected="$root/packaging/pypi/expected-wheel-files.txt"
sdist_expected="$root/packaging/pypi/expected-sdist-files.txt"
wheel_actual="$actual_dir/wheel.txt"
sdist_actual="$actual_dir/sdist.txt"

[ -f "$wheel_expected" ] || {
  printf '%s\n' "missing expected list: $wheel_expected" >&2
  exit 1
}
[ -f "$sdist_expected" ] || {
  printf '%s\n' "missing expected list: $sdist_expected" >&2
  exit 1
}

inspect_archive wheel "$wheel" "$wheel_actual"
inspect_archive sdist "$sdist" "$sdist_actual"

status=0
diff -u "$wheel_expected" "$wheel_actual" || status=1
diff -u "$sdist_expected" "$sdist_actual" || status=1
[ "$status" -eq 0 ] || exit 1
uv run --no-project --python 3.12 python packaging/release/verify_dist.py "$dist_dir"
printf '%s\n' "$dist_dir"
