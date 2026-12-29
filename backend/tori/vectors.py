"""Text as vectors, kept in PostgreSQL by pgvector to find what is closest in meaning.

The model is small and runs here, so no question leaves the server. Without it the search
still works on letters alone (pg_trgm). Download it once, from backend/:
    uv run --locked python -m tori.vectors
"""

import hashlib
import logging
import os
from collections.abc import Callable
from functools import cache
from pathlib import Path
from threading import Lock
from typing import Any
from urllib.request import urlopen

import numpy as np
import numpy.typing as npt
from sqlalchemy import ColumnElement, Dialect, Float, bindparam
from sqlalchemy.types import UserDefinedType

Vector = npt.NDArray[np.float32]
Embed = Callable[[str], Vector]

folder = Path(
    os.environ.get("TORI_EMBEDDINGS", Path(__file__).parents[1] / "embeddings")
)
# Keep the revision and the checksums equal to those in the Dockerfile.
# Another model, or other words in front of a text (knowledge._spoken), needs a migration with
# UPDATE knowledge_texts SET embedding = NULL: only texts without a vector get a new one.
source = (
    "https://huggingface.co/intfloat/multilingual-e5-small/resolve/"
    "614241f622f53c4eeff9890bdc4f31cfecc418b3/"
)
files = {
    "model.onnx": (
        "onnx/model_qint8_avx512_vnni.onnx",
        "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
    ),
    "pieces.model": (
        "sentencepiece.bpe.model",
        "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
    ),
}


class Embedding(UserDefinedType[Vector]):
    """A column of pgvector. The model gives 384 numbers for each text."""

    cache_ok = True

    def get_col_spec(self, **kw: Any) -> str:
        return "vector(384)"

    def bind_processor(self, dialect: Dialect) -> Callable[[Vector | None], str | None]:
        return lambda value: None if value is None else str(value.tolist())


def closeness(column: Any, vector: Vector) -> ColumnElement[float]:
    """How alike two texts are in meaning: the cosine of the angle between them."""
    asked = bindparam(None, vector, type_=Embedding())
    distance: ColumnElement[float] = column.op("<=>", return_type=Float)(asked)
    return 1 - distance


def numbered(pieces: list[int]) -> list[int]:
    """Pieces as the model wants them: one higher, with 0, 2 and 3 for start, end and
    unknown. The tokenizers package gives the same but takes 270 MB more memory.

    Rare characters turn one question into hundreds of pieces, and 512 take a quarter of a
    second. shortcut: what comes after 126 pieces does not count, raise it when paragraphs
    of the journal get longer (the longest has 136, the longest question of the trial 27).
    """
    return [0, *(piece + 1 if piece else 3 for piece in pieces[:126]), 2]


one_at_a_time = Lock()


def encoder() -> Embed | None:
    with one_at_a_time:  # Two first questions at once would load the model twice.
        return _loaded()


@cache
def _loaded() -> Embed | None:
    """The model, or nothing when its files are missing, damaged or do not load."""
    if not all((folder / name).is_file() for name in files):
        return None
    try:
        for name, (_, digest) in files.items():
            with (folder / name).open("rb") as file:
                if hashlib.file_digest(file, "sha256").hexdigest() != digest:
                    raise ValueError(f"{name} is damaged")
        return _load()
    except Exception as error:  # noqa: BLE001 - the search goes on with letters alone
        logging.getLogger(__name__).error(
            "Search model not loaded: %s: %s", type(error).__name__, error
        )
        return None


def _load() -> Embed:
    # By default the runtime reports its use to Microsoft.
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    import onnxruntime
    from sentencepiece import SentencePieceProcessor

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 1  # Leaves the other core to the site.
    # A processor without VNNI, as on the server, overflows with this model and says nothing:
    # a third of the test questions got another closest text. This takes 2 ms more.
    options.add_session_config_entry("session.x64quantprecision", "1")
    session = onnxruntime.InferenceSession(
        str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"]
    )
    pieces = SentencePieceProcessor(model_file=str(folder / "pieces.model"))
    names = {item.name for item in session.get_inputs()}
    # Twenty long texts at once took 600 MB more. A question takes 10 ms, so it can wait.
    turn = Lock()

    def embed(text: str) -> Vector:
        ids = np.array([numbered(pieces.encode(text))], dtype=np.int64)
        inputs = {
            "input_ids": ids,
            "attention_mask": np.ones_like(ids),
            "token_type_ids": np.zeros_like(ids),
        }
        with turn:
            output = session.run(None, {k: v for k, v in inputs.items() if k in names})
        mean: Vector = output[0][0].mean(axis=0)
        return np.asarray(mean / np.linalg.norm(mean), dtype=np.float32)

    return embed


def download() -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, (path, digest) in files.items():
        with urlopen(source + path, timeout=300) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit(f"{name} does not match its expected checksum")
        (folder / name).write_bytes(data)
        print(f"{folder / name}: {len(data) / 1e6:.0f} MB")


if __name__ == "__main__":
    download()
