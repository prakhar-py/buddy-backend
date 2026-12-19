#!/bin/sh
# Run with the API environment active. Weights are kept outside the repository.
set -eu
target=${BUDDY_TTS_DIR:?Set BUDDY_TTS_DIR to a writable absolute path}
python3 -m pip install --only-binary=:all: "supertonic==1.3.1"
url=https://huggingface.co/Supertone/supertonic-3/resolve/3cadd1ee6394adea1bd021217a0e650ede09a323
mkdir -p "$target/onnx" "$target/voice_styles"
for f in LICENSE config.json onnx/tts.json onnx/unicode_indexer.json onnx/duration_predictor.onnx onnx/text_encoder.onnx onnx/vector_estimator.onnx onnx/vocoder.onnx voice_styles/F1.json voice_styles/F2.json voice_styles/F3.json voice_styles/F4.json voice_styles/F5.json voice_styles/M1.json voice_styles/M2.json voice_styles/M3.json voice_styles/M4.json voice_styles/M5.json; do
    curl -fsSL --retry 3 "$url/$f" -o "$target/$f.part"
    mv "$target/$f.part" "$target/$f"
done
