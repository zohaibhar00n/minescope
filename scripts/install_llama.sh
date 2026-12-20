#!/usr/bin/env bash
# Installs llama.cpp's llama-server on an Ubuntu x64 GitHub runner.
# Tries the official prebuilt CPU release first, then builds the same tag from source.
set -euo pipefail
TAG="${LLAMA_CPP_TAG:?set LLAMA_CPP_TAG, e.g. b13551}"
DEST="${1:-$HOME/llama-bin}"
mkdir -p "$DEST"
if [ -x "$DEST/llama-server" ]; then
  echo "llama-server already present (cache hit)"; "$DEST/llama-server" --version || true; exit 0
fi
ASSET="llama-${TAG}-bin-ubuntu-x64.tar.gz"
URL="https://github.com/ggml-org/llama.cpp/releases/download/${TAG}/${ASSET}"
TMP="$(mktemp -d)"
if curl -fsSL --retry 3 -o "$TMP/$ASSET" "$URL"; then
  tar -xzf "$TMP/$ASSET" -C "$TMP"
  BIN="$(find "$TMP" -type f -name llama-server | head -1)"
  if [ -n "$BIN" ]; then
    cp -a "$(dirname "$BIN")"/. "$DEST"/
    chmod +x "$DEST/llama-server"
    if LD_LIBRARY_PATH="$DEST" "$DEST/llama-server" --version; then exit 0; fi
  fi
  echo "prebuilt binary unusable, building from source"
else
  echo "prebuilt release not found at $URL, building from source"
fi
sudo apt-get update -qq && sudo apt-get install -y -qq cmake build-essential >/dev/null
git clone --depth 1 --branch "$TAG" https://github.com/ggml-org/llama.cpp "$TMP/src"
cmake -S "$TMP/src" -B "$TMP/build" -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON \
  -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DBUILD_SHARED_LIBS=OFF >/dev/null
cmake --build "$TMP/build" --config Release -j"$(nproc)" --target llama-server
cp "$TMP/build/bin/llama-server" "$DEST/"
"$DEST/llama-server" --version
