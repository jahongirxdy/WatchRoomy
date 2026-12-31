#!/usr/bin/env bash
# Build standalone, LGPL-configured FFmpeg utilities from the same source on every OS.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$root/build/ffmpeg"
version=8.1.4
archive="ffmpeg-$version.tar.xz"
mkdir -p "$work" "$work/bin"
cd "$work"
if [[ ! -f "$archive" ]]; then
  curl -fL --retry 3 "https://ffmpeg.org/releases/$archive" -o "$archive.download"
  mv "$archive.download" "$archive"
fi
hash=8155bdaf6640bfcec206d543a152832d1737a225eb64edf7d9e4f912f0f04bac
if command -v sha256sum >/dev/null; then
  echo "$hash  $archive" | sha256sum -c -
else
  echo "$hash  $archive" | shasum -a 256 -c -
fi
tar xf "$archive"
cd "ffmpeg-$version"
flags=(--disable-autodetect --disable-network --disable-doc --disable-debug --disable-ffplay
       --disable-x86asm --disable-devices --disable-encoders --enable-encoder=aac,webvtt,srt)
suffix=""
if [[ "$(uname -s)" == *NT* ]]; then
  flags+=(--target-os=mingw32 --extra-ldflags=-static)
  suffix=".exe"
fi
./configure "${flags[@]}" > "$work/configure.log" || { tail -60 ffbuild/config.log; exit 1; }
make -j"${NUMBER_OF_PROCESSORS:-$(getconf _NPROCESSORS_ONLN || echo 2)}" V=0 > "$work/make.log" || { tail -50 "$work/make.log"; exit 1; }
for tool in ffmpeg ffprobe; do
  cp "$tool$suffix" "$work/bin/"
  "$work/bin/$tool$suffix" -version | sed -n '1p'
done
