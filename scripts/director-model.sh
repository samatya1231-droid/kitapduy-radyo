#!/usr/bin/env bash
# Runs separately from the recording step, without API credentials.
set -euo pipefail
release=b8390
base="$RUNNER_TEMP/radio-director"
mkdir -p "$base"
cd "$base"
fetch() {
  curl --fail --location --silent --show-error --proto '=https' --proto-redir '=https' \
    --connect-timeout 12 --retry 1 --max-time 165 --retry-max-time 175 "$1" --output "$2"
  printf '%s  %s\n' "$3" "$2" | sha256sum --check -
}
fetch "https://github.com/ggml-org/llama.cpp/releases/download/$release/llama-$release-bin-ubuntu-x64.tar.gz" \
  engine.tar.gz c60c52bf6abca05c6a3161e5578d6b1e6ad2167e65ed3c4749c300f47dc50632
tar -xzf engine.tar.gz --no-same-owner --strip-components=1
LD_LIBRARY_PATH="$base" ./llama-completion --version
fetch 'https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/bc640142c66e1fdd12af0bd68f40445458f3869b/Qwen3-4B-Q4_K_M.gguf?download=true' \
  director.gguf 7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5
printf 'RADIO_MODEL_DIR=%s\n' "$base" >> "$GITHUB_ENV"
