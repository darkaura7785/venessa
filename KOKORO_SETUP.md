# Vanessa local GPU voice

Vanessa uses the free, local Kokoro-FastAPI service for English replies when it is available. Her existing Hindi Neural voice and Windows speech fallback remain available. The local TTS project has an isolated Python environment under `tools/Kokoro-FastAPI`; it does not replace Vanessa's Python environment or microphone/ASR packages.

## Install or repair the GPU environment

Run these commands in PowerShell from the assistant project root:

```powershell
if (-not (Test-Path -LiteralPath 'tools/Kokoro-FastAPI')) { git clone --depth 1 https://github.com/remsky/Kokoro-FastAPI.git tools/Kokoro-FastAPI }
Set-Location tools/Kokoro-FastAPI
uv python install 3.12
uv sync --extra gpu
uv pip install --python .venv\Scripts\python.exe torch==2.8.0+cu126 --index-url https://download.pytorch.org/whl/cu126
uv run --no-sync python docker/scripts/download_model.py --output api/src/models/v1_0
Set-Location ..\..
```

The explicit CUDA wheel step matters on this Windows host: its `AMD64` Python platform marker caused the upstream optional extra to select CPU PyTorch. Kokoro-FastAPI's CUDA 12.6 wheel supports RTX 40-series GPUs. Docker/WSL is not required; WSL virtualization is disabled on this PC.

## Start and check the service

Vanessa starts the local service in the background when the desktop backend starts. To run it manually, open another PowerShell window in the project root and run:

```powershell
.\start_kokoro.ps1
```

In a second window, verify the service and CUDA backend:

```powershell
Invoke-RestMethod http://127.0.0.1:8880/health
& .\tools\Kokoro-FastAPI\.venv\Scripts\python.exe -c "import torch; print('CUDA:', torch.cuda.is_available(), torch.version.cuda); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'No CUDA device')"
Invoke-RestMethod http://127.0.0.1:8880/v1/audio/voices
```

Kokoro uses the weighted voice blend `af_bella(2)+af_nicole(1)` at speed `0.90`. Text for speech is stripped of Markdown, code blocks, and URLs. Sentence audio is synthesized ahead while the current sentence plays. Vanessa's FreeLLMAPI endpoint is tried before the remote conversational fallbacks. Repeated weather lookups are cached for five minutes and headlines for one minute; the CPU telemetry path no longer waits for an extra sampling interval.

The current FreeLLMAPI handler returns a complete response rather than streamed tokens. Consequently Vanessa can stream sentence audio from Kokoro after the LLM response arrives, but cannot begin speaking the first sentence while that LLM is still generating without changing that endpoint's streaming contract.
