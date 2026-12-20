#!/usr/bin/env bash
# Installs what `dvdrip translate` needs, without sudo: llama.cpp (24 MB), which
# runs language models, and Tencent's Hy-MT3 30B translation model (19.5 GB,
# Apache 2.0 licence). Run it again to continue an interrupted download.
# The model needs about 22 GB of free memory while translating.
set -euo pipefail

LLAMA=b13526
LLAMA_SHA256=517848f4ca9a4cee721bbfda48c410cc899716a2832d7dfb4edb7f57fdddde96
MODEL=Hy-MT3-30B-A3B-Q4_K_M.gguf
MODEL_COMMIT=f42e8581c94e4d1b2259d6171fa199a7fae56edd
MODEL_SHA256=6e301af0e6d374ff16953dd61665c53e2993ef0b439e2d5ee28f1b6f6570bfea

mkdir -p ~/models ~/.local/share/dvdrip

if [ ! -x ~/.local/share/dvdrip/llama.cpp/llama-server ]; then
  WORK=$(mktemp -d)
  trap 'rm -rf "$WORK"' EXIT
  curl -fSL -o "$WORK/llama.tar.gz" \
    "https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA/llama-$LLAMA-bin-ubuntu-x64.tar.gz"
  echo "$LLAMA_SHA256  $WORK/llama.tar.gz" | sha256sum -c -
  tar xzf "$WORK/llama.tar.gz" -C "$WORK"
  mv "$WORK/llama-$LLAMA" ~/.local/share/dvdrip/llama.cpp
fi

if [ ! -f ~/models/$MODEL ]; then
  curl -fSL -C - --retry 5 -o ~/models/$MODEL.part \
    "https://huggingface.co/tencent/Hy-MT3-30B-A3B-GGUF/resolve/$MODEL_COMMIT/$MODEL"
  echo "$MODEL_SHA256  $HOME/models/$MODEL.part" | sha256sum -c -
  mv ~/models/$MODEL.part ~/models/$MODEL
fi

echo "Ready. Try: ./dvdrip translate FILE"
