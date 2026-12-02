"""Small Windows compatibility fix for SpeechRecognition's bundled FLAC tool."""
import os


def install_flac_converter_fallback():
    """Use SpeechRecognition's bundled Windows converter when platform.machine is blank."""
    try:
        import speech_recognition.audio as audio_module
    except ImportError:
        return

    original = audio_module.get_flac_converter
    if getattr(original, "_vanessa_windows_fallback", False):
        return

    def get_flac_converter():
        try:
            return original()
        except OSError:
            if os.name == "nt":
                bundled = os.path.join(os.path.dirname(audio_module.__file__), "flac-win32.exe")
                if os.path.isfile(bundled):
                    return bundled
            raise

    get_flac_converter._vanessa_windows_fallback = True
    audio_module.get_flac_converter = get_flac_converter
