# all-MiniLM-L6-v2 (quantized ONNX)

- Source: https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2 (`onnx/model_quint8_avx2.onnx`, `tokenizer.json`)
- Licence: **Apache-2.0** (see `README.md` in this folder, the upstream model card)
- Used unchanged as M1 (sentence embeddings) in `backend/app/ml/embed.py`: mean pooling + L2 normalisation.
- Checked against the sentence-transformers reference: per-sentence cosine ≥ 0.99.
