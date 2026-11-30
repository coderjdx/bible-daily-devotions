#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
TOOLCHAIN_DIR="/Users/michdeleon/.gemini/antigravity/scratch/android-toolchain"

export JAVA_HOME="$TOOLCHAIN_DIR/jdk-17/Contents/Home"
export ANDROID_HOME="$TOOLCHAIN_DIR/sdk"
export ANDROID_SDK_ROOT="$TOOLCHAIN_DIR/sdk"
GRADLE_BIN="$TOOLCHAIN_DIR/gradle-8.7/bin/gradle"

ASSETS_WWW="$SCRIPT_DIR/app/src/main/assets/www"
rm -rf "$ASSETS_WWW"
mkdir -p "$ASSETS_WWW"

cp "$ROOT_DIR/index.html" "$ASSETS_WWW/"
cp "$ROOT_DIR/manifest.json" "$ASSETS_WWW/"
cp -R "$ROOT_DIR/css" "$ASSETS_WWW/"
cp -R "$ROOT_DIR/js" "$ASSETS_WWW/"
cp -R "$ROOT_DIR/data" "$ASSETS_WWW/"
cp -R "$ROOT_DIR/icons" "$ASSETS_WWW/"

cd "$SCRIPT_DIR"
"$GRADLE_BIN" assembleRelease --no-daemon

APK_OUT="$SCRIPT_DIR/app/build/outputs/apk/release/app-release.apk"
ls -lh "$APK_OUT"
