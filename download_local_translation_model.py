"""Download NLLB model weights and tokenizer files for offline translation."""

import hashlib
from pathlib import Path
import time

from huggingface_hub import snapshot_download
import requests


ROOT = Path(__file__).resolve().parent
MODEL_DIR = ROOT / "models" / "nllb-200-distilled-600M-ct2-int8"
TOKENIZER_DIR = ROOT / "models" / "nllb-200-distilled-600M-tokenizer"
MODEL_REPO = "mydubber-org/nllb-200-distilled-600M-ct2-int8"
MODEL_REVISION = "9e63a771e9ec358ef812d2ea149d97e16d5f8cee"
MODEL_URL = (
    "https://huggingface.co/" + MODEL_REPO + "/resolve/" + MODEL_REVISION + "/model.bin"
)
MODEL_SIZE = 619704329
MODEL_SHA256 = "2dd4860e679616ff223f46b7d8262d816996a7f25aea0adc39836131b1ef8558"


def download_model_weights():
    """Download in resumable byte ranges to handle interrupted large-file transfers."""
    final_path = MODEL_DIR / "model.bin"
    partial_path = MODEL_DIR / "model.bin.part"
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    if final_path.is_file() and final_path.stat().st_size == MODEL_SIZE:
        return

    session = requests.Session()
    with session.head(MODEL_URL, allow_redirects=True, timeout=60) as response:
        response.raise_for_status()
        remote_size = int(response.headers.get("Content-Length", "0"))
    if remote_size != MODEL_SIZE:
        raise RuntimeError(f"Unexpected model file size: {remote_size} bytes")

    chunk_size = 16 * 1024 * 1024
    start = partial_path.stat().st_size if partial_path.exists() else 0
    if start > MODEL_SIZE:
        partial_path.unlink()
        start = 0

    with partial_path.open("r+b" if partial_path.exists() else "wb") as output:
        while start < MODEL_SIZE:
            end = min(start + chunk_size, MODEL_SIZE) - 1
            expected = end - start + 1
            last_error = None
            for attempt in range(5):
                try:
                    with session.get(
                        MODEL_URL,
                        headers={"Range": f"bytes={start}-{end}"},
                        stream=True,
                        allow_redirects=True,
                        timeout=(30, 120),
                    ) as response:
                        if response.status_code != 206:
                            raise RuntimeError(
                                f"Model host did not honor byte range (HTTP {response.status_code})."
                            )
                        content_range = response.headers.get("Content-Range", "")
                        if not content_range.startswith(f"bytes {start}-{end}/"):
                            raise RuntimeError(f"Unexpected Content-Range header: {content_range}")
                        output.seek(start)
                        received = 0
                        for block in response.iter_content(chunk_size=1024 * 1024):
                            if block:
                                output.write(block)
                                received += len(block)
                        if received != expected:
                            raise IOError(f"Incomplete model chunk: received {received} of {expected} bytes")
                    last_error = None
                    break
                except Exception as error:
                    last_error = error
                    output.seek(start)
                    output.truncate(start)
                    time.sleep(min(2 ** attempt, 10))
            if last_error:
                raise RuntimeError(f"Could not download model bytes {start}-{end}: {last_error}")
            start = end + 1
            print(f"Downloaded {start / 1024 / 1024:.0f} / {MODEL_SIZE / 1024 / 1024:.0f} MB", flush=True)

    hasher = hashlib.sha256()
    with partial_path.open("rb") as model_file:
        for block in iter(lambda: model_file.read(8 * 1024 * 1024), b""):
            hasher.update(block)
    digest = hasher.hexdigest()
    if digest != MODEL_SHA256:
        raise RuntimeError(f"Model checksum mismatch: {digest}")
    partial_path.replace(final_path)


def main():
    print("Downloading the quantized NLLB translation model (about 630 MB)...")
    snapshot_download(
        repo_id=MODEL_REPO,
        revision=MODEL_REVISION,
        local_dir=str(MODEL_DIR),
        allow_patterns=["config.json", "sentencepiece.bpe.model", "shared_vocabulary.json", "LICENSE"],
    )
    download_model_weights()
    print("Downloading the small official NLLB tokenizer files...")
    snapshot_download(
        repo_id="facebook/nllb-200-distilled-600M",
        revision="f8d333a098d19b4fd9a8b18f94170487ad3f821d",
        local_dir=str(TOKENIZER_DIR),
        allow_patterns=["tokenizer_config.json", "special_tokens_map.json", "sentencepiece.bpe.model"],
    )
    print(f"Offline translation model installed under: {ROOT / 'models'}")
    print("NLLB weights are licensed for noncommercial use (CC BY-NC 4.0).")


if __name__ == "__main__":
    main()
