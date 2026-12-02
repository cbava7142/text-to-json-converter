#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
OUTPUT_PATH="${1:-$ROOT_DIR/text-to-json-converter_1.0.0_amd64.deb}"

if ! command -v dpkg-deb >/dev/null 2>&1; then
    printf 'dpkg-deb is required to build the package.\n' >&2
    exit 1
fi

WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/text-to-json-converter.XXXXXX")"
trap 'rm -rf -- "$WORK_DIR"' EXIT

PACKAGE_ROOT="$WORK_DIR/package"
install -d \
    "$PACKAGE_ROOT/DEBIAN" \
    "$PACKAGE_ROOT/usr/bin" \
    "$PACKAGE_ROOT/usr/lib/text-to-json-converter" \
    "$PACKAGE_ROOT/usr/share/applications" \
    "$PACKAGE_ROOT/usr/share/metainfo" \
    "$PACKAGE_ROOT/usr/share/icons/hicolor/scalable/apps" \
    "$PACKAGE_ROOT/usr/share/doc/text-to-json-converter"

install -d "$PACKAGE_ROOT/usr/lib/text-to-json-converter/text_to_json_converter"
find "$ROOT_DIR/src/text_to_json_converter" -maxdepth 1 -type f -name '*.py' \
    -exec install -m 0644 {} "$PACKAGE_ROOT/usr/lib/text-to-json-converter/text_to_json_converter/" \;
install -m 0644 "$ROOT_DIR/packaging/debian/control" "$PACKAGE_ROOT/DEBIAN/control"
install -m 0755 "$ROOT_DIR/packaging/text-to-json-gui" \
    "$PACKAGE_ROOT/usr/bin/text-to-json-gui"
install -m 0755 "$ROOT_DIR/packaging/text-to-json" \
    "$PACKAGE_ROOT/usr/bin/text-to-json"
install -m 0644 "$ROOT_DIR/packaging/text-to-json-converter.desktop" \
    "$PACKAGE_ROOT/usr/share/applications/text-to-json-converter.desktop"
install -m 0644 "$ROOT_DIR/packaging/text-to-json-converter.metainfo.xml" \
    "$PACKAGE_ROOT/usr/share/metainfo/text-to-json-converter.metainfo.xml"
install -m 0644 "$ROOT_DIR/assets/text-to-json-converter.svg" \
    "$PACKAGE_ROOT/usr/share/icons/hicolor/scalable/apps/text-to-json-converter.svg"
install -m 0644 "$ROOT_DIR/LICENSE" \
    "$PACKAGE_ROOT/usr/share/doc/text-to-json-converter/LICENSE"
install -m 0644 "$ROOT_DIR/README.md" \
    "$PACKAGE_ROOT/usr/share/doc/text-to-json-converter/README.md"

mkdir -p "$(dirname "$OUTPUT_PATH")"
dpkg-deb --build --root-owner-group "$PACKAGE_ROOT" "$WORK_DIR/package.deb" >/dev/null
install -m 0644 "$WORK_DIR/package.deb" "$OUTPUT_PATH"
printf 'Built %s\n' "$OUTPUT_PATH"
