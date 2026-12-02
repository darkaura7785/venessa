# Offline voice translation

The assistant uses a pre-trained NLLB-200 translation model locally; it does not train from your voice. It supports Japanese, Simplified and Traditional Chinese, Hebrew, Hindi, Bhojpuri, Korean, and the additional languages mapped in `main2updated.py`.

## Install the model once

From the project folder, run:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-translation.txt
.venv\Scripts\python.exe download_local_translation_model.py
```

The quantized model download is about 630 MB. Translation itself runs locally. The assistant speaks each translation with a matching Microsoft neural voice, which needs an internet connection. Speech recognition uses Google's service and also needs internet access.

Bhojpuri currently uses the Hindi voice because the available voice service does not list a Bhojpuri voice.

The same local model also translates Hindi voice/text commands into English for Vanessa's existing command routes and translates short English action confirmations back into Hindi. Conversation replies follow the language used by the user, including casual Hinglish. Speech recognition uses both Indian English and Hindi locale passes; it needs an internet connection. The desktop app prefers `en-IN-NeerjaNeural` for English and `hi-IN-SwaraNeural` for Hindi, with installed Windows speech voices as a fallback.

The NLLB weights are licensed CC BY-NC 4.0 for noncommercial use. The model is pre-trained by Meta and distributed here in a CPU-friendly quantized format.
