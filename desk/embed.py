"""Turns text into vectors with bge-small on the processor (about 5 ms), so routing and caching never need the graphics card."""
import os
from pathlib import Path

import numpy as np

os.environ["ORT_DISABLE_TELEMETRY"] = "1"  # before the import, otherwise onnxruntime reports its use to Microsoft
import onnxruntime as ort
from tokenizers import Tokenizer

MODELS = Path(os.environ.get("DESK_MODELS", Path(__file__).resolve().parent.parent / "models"))


class Embedder:
    def __init__(self, threads=int(os.environ.get("DESK_EMBED_THREADS", 2))):
        o = ort.SessionOptions()
        o.intra_op_num_threads = threads
        o.inter_op_num_threads = 1
        self.model = ort.InferenceSession(MODELS / "bge-small.onnx", o, providers=["CPUExecutionProvider"])
        self.names = {i.name for i in self.model.get_inputs()}
        self.tok = Tokenizer.from_file(str(MODELS / "bge-small-tokenizer.json"))
        self.tok.enable_truncation(256)
        self.tok.enable_padding()

    def __call__(self, texts, batch=64):
        out = []
        for i in range(0, len(texts), batch):
            enc = self.tok.encode_batch(texts[i:i + batch])
            ids = np.array([e.ids for e in enc], np.int64)
            feed = dict(input_ids=ids, attention_mask=np.array([e.attention_mask for e in enc], np.int64), token_type_ids=np.zeros_like(ids))
            v = self.model.run(None, {k: x for k, x in feed.items() if k in self.names})[0][:, 0]
            out.append(v / np.linalg.norm(v, axis=1, keepdims=True))
        return np.concatenate(out).astype(np.float32)
