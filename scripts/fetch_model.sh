#!/usr/bin/env bash
# Downloads a GGUF model from Hugging Face (public, no token) and checks it is a GGUF file.
set -euo pipefail
REPO="${1:?hf repo}"; FILE="${2:?file}"; DEST="${3:-$HOME/models}"
mkdir -p "$DEST"
OUT="$DEST/$FILE"
if [ -s "$OUT" ] && [ "$(head -c 4 "$OUT")" = "GGUF" ]; then echo "model cached: $OUT"; exit 0; fi
URL="https://huggingface.co/${REPO}/resolve/main/${FILE}?download=true"
curl -fL --retry 4 --retry-delay 10 -o "$OUT.part" "$URL"
if [ "$(head -c 4 "$OUT.part")" != "GGUF" ]; then echo "downloaded file is not GGUF"; rm -f "$OUT.part"; exit 1; fi
mv "$OUT.part" "$OUT"
ls -l "$OUT"; sha256sum "$OUT" | tee "$OUT.sha256"
