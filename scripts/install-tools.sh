#!/usr/bin/env bash
# Installs the DVD ripping tools on Ubuntu: MakeMKV (built from source),
# ffmpeg, HandBrakeCLI and Tesseract. Run as your normal user; it calls sudo when needed.
#
# MakeMKV rips DVDs without a key, but each version stops working about 60 days
# after release. To update: set VERSION and both checksums from
# https://www.makemkv.com/download/ and run this again.
set -euo pipefail

VERSION=2.1.0
OSS_SHA256=352123e47030b2445817900f4553940935e973490831e5bae10dc724903f3161
BIN_SHA256=4f8b9d23bca6721193faf65be88acfa02513a7a683cb4deaf87cf17170c51b79

[ "$EUID" -ne 0 ] || { echo "Run this as your normal user, not with sudo."; exit 1; }

sudo apt-get update
sudo apt-get install -y build-essential pkg-config curl ca-certificates eject \
  libssl-dev libexpat1-dev libavcodec-dev zlib1g-dev ffmpeg handbrake-cli tesseract-ocr

BUILD=$(mktemp -d)
trap 'rm -rf "$BUILD"' EXIT
cd "$BUILD"

for part in oss bin; do
  curl -fSLO "https://www.makemkv.com/download/makemkv-$part-$VERSION.tar.gz"
done
sha256sum -c - <<SUMS
$OSS_SHA256  makemkv-oss-$VERSION.tar.gz
$BIN_SHA256  makemkv-bin-$VERSION.tar.gz
SUMS
for part in oss bin; do tar xzf "makemkv-$part-$VERSION.tar.gz"; done

(cd "makemkv-oss-$VERSION" && ./configure --disable-gui && make -j"$(nproc)" && sudo make install)

# Shows MakeMKV's licence agreement, which you need to accept.
(cd "makemkv-bin-$VERSION" && make && sudo make install)
sudo ldconfig

echo
echo "Installed: $(command -v makemkvcon) $(command -v HandBrakeCLI) $(command -v ffprobe) $(command -v tesseract)"
