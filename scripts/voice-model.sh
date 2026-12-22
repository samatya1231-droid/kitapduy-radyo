#!/usr/bin/env bash
# Optional CPU-only cast check. No recording credentials, no episode data.
set -euo pipefail
model="$RUNNER_TEMP/wespeaker_en_voxceleb_resnet34_LM.onnx"
curl --fail --location --silent --show-error --proto '=https' --proto-redir '=https' \
    --connect-timeout 10 --retry 1 --max-time 90 --retry-max-time 100 \
    'https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx' \
    --output "$model"
printf '%s  %s\n' 'ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b' "$model" | sha256sum --check -
# GitHub-hosted Linux x64, Python 3.12. Keep the main audio environment usable if unavailable.
python3 -m pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: \
    --timeout 20 --retries 1 --require-hashes -r scripts/voice-model.txt
RADIO_SPEAKER_MODEL="$model" python3 -B -c 'from radio_identity import encoder; assert encoder().dim == 256'
printf 'RADIO_SPEAKER_MODEL=%s\n' "$model" >> "$GITHUB_ENV"
