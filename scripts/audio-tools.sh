#!/usr/bin/env bash
# FFmpeg comes from Ubuntu. An unrelated third-party feed must not block a session.
set -euo pipefail
if command -v ffmpeg >/dev/null && command -v ffprobe >/dev/null; then
  exit 0
fi

sources=()
if [[ -s /etc/apt/sources.list.d/ubuntu.sources ]]; then
  sources=(-o Dir::Etc::sourcelist=/etc/apt/sources.list.d/ubuntu.sources -o Dir::Etc::sourceparts=-)
elif [[ -s /etc/apt/sources.list ]]; then
  sources=(-o Dir::Etc::sourcelist=/etc/apt/sources.list -o Dir::Etc::sourceparts=-)
fi
sudo apt-get "${sources[@]}" -o Acquire::Retries=3 update -qq
sudo apt-get "${sources[@]}" -o Acquire::Retries=3 install -y --no-install-recommends ffmpeg
command -v ffmpeg
command -v ffprobe
