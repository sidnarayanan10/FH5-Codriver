"""Offline speech on a background thread, so talking never slows the driving loop.

codriver.py always prints each callout itself. If speech is switched off or
broken, you therefore still see the text.

Backends are tried in order:
  1. PiperBackend   - fast, natural offline neural voice (put a .onnx model in data/voices/)
  2. Pyttsx3Backend - built-in Windows SAPI / macOS voices
  3. MacSayBackend  - macOS 'say' command fallback

To use a different text-to-speech engine, write a class with a speak(text)
method that waits until the speech has finished, then pass it in:
    Speaker(backends=[MyEngine])
"""

import io
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

SPEECH_RATE = 230  # words per minute for pyttsx3 / macOS say
PIPER_LENGTH_SCALE = 0.68  # < 1.0 = faster, energetic co-driver cadence
STUCK_AFTER_S = 15.0  # a callout lasts about 1-2 s, so this means it has hung
VOICES_DIR = Path(__file__).resolve().parent / "data" / "voices"


class PiperBackend:
    """Fast offline neural TTS via piper-tts. Loads the .onnx model once into RAM."""

    name = "piper"

    def __init__(self, model_path=None):
        from piper.voice import PiperVoice

        path = Path(model_path) if model_path else self._find_model()
        if path is None or not path.exists():
            raise FileNotFoundError(f"no .onnx voice model found in {VOICES_DIR}")
        self._voice = PiperVoice.load(str(path))
        self._syn_config = self._make_config()

    @staticmethod
    def _find_model():
        if not VOICES_DIR.is_dir():
            return None
        models = sorted(VOICES_DIR.glob("*.onnx"))
        return models[0] if models else None

    @staticmethod
    def _make_config():
        """Build SynthesisConfig for piper-tts >= 1.3, or None for older versions."""
        for module_name in ("piper", "piper.config", "piper_tts", "piper_tts.config"):
            try:
                mod = __import__(module_name, fromlist=["SynthesisConfig"])
                return mod.SynthesisConfig(length_scale=PIPER_LENGTH_SCALE)
            except Exception:
                continue
        return None

    def _synthesize_wav_bytes(self, text):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav_file:
            if hasattr(self._voice, "synthesize_wav"):
                # piper-tts >= 1.3
                if self._syn_config is not None:
                    self._voice.synthesize_wav(text, wav_file, syn_config=self._syn_config)
                else:
                    self._voice.synthesize_wav(text, wav_file)
            else:
                # piper-tts <= 1.2
                self._voice.synthesize(text, wav_file, length_scale=PIPER_LENGTH_SCALE)
        return buf.getvalue()

    def speak(self, text):
        wav_bytes = self._synthesize_wav_bytes(text)
        if sys.platform == "win32":
            import winsound

            # SND_MEMORY plays directly from RAM and waits until finished.
            winsound.PlaySound(wav_bytes, winsound.SND_MEMORY)
        elif sys.platform == "darwin":
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp.write(wav_bytes)
                tmp_path = tmp.name
            try:
                subprocess.run(["afplay", tmp_path], check=True, timeout=STUCK_AFTER_S)
            finally:
                os.unlink(tmp_path)
        else:
            raise RuntimeError("PiperBackend playback is configured for Windows and macOS")


class Pyttsx3Backend:
    """Uses SAPI on Windows and the built-in voices on macOS."""

    name = "pyttsx3"

    def __init__(self):
        # Everything happens on the speech thread because Windows speech (COM)
        # has to be set up on the same thread that uses it.
        if sys.platform == "win32":
            import ctypes

            ctypes.windll.ole32.CoInitialize(None)
        import pyttsx3

        self._pyttsx3 = pyttsx3
        self._new_engine()  # fail now, not on the first callout

    def _new_engine(self):
        engine = self._pyttsx3.init()
        engine.setProperty("rate", SPEECH_RATE)
        return engine

    def speak(self, text):
        # A fresh engine each time avoids a common pyttsx3 problem where only
        # the first sentence is ever spoken.
        engine = self._new_engine()
        engine.say(text)
        engine.runAndWait()
        engine.stop()


class MacSayBackend:
    """Backup for macOS: the built-in 'say' command."""

    name = "macOS say"

    def __init__(self):
        if sys.platform != "darwin":
            raise RuntimeError("only available on macOS")

    def speak(self, text):
        subprocess.run(["say", "-r", str(SPEECH_RATE), text], check=True, timeout=STUCK_AFTER_S)


class Speaker:
    def __init__(self, enabled=True, backends=(PiperBackend, Pyttsx3Backend, MacSayBackend)):
        self.enabled = enabled
        self._backends = list(backends)  # tried in order
        self._queue = queue.Queue()
        self._busy_since = None
        self._generation = 0  # goes up when a stuck thread is replaced
        if enabled:
            self._start_worker()

    def say(self, text, urgent=False):
        """Queue text to be spoken. Returns immediately."""
        if not self.enabled:
            return
        self._replace_if_stuck()
        # Old advice is useless once the car has moved on, so drop whatever is
        # still waiting. The exception: normal advice never replaces urgent advice.
        waiting = self._drain()
        if not urgent:
            for item in waiting:
                if item[1]:
                    self._queue.put(item)
        self._queue.put((text, urgent))

    def close(self, timeout=6.0):
        """Give the last callout a moment to finish before the program exits."""
        deadline = time.monotonic() + timeout
        while self.enabled and time.monotonic() < deadline:
            if self._queue.empty() and self._busy_since is None:
                break
            time.sleep(0.05)
        self.enabled = False

    # ---- internals -------------------------------------------------------------
    def _drain(self):
        items = []
        while True:
            try:
                items.append(self._queue.get_nowait())
            except queue.Empty:
                return items

    def _start_worker(self):
        self._generation += 1
        self._busy_since = time.monotonic()  # starting up counts as busy
        threading.Thread(target=self._work, args=(self._generation,), daemon=True).start()

    def _replace_if_stuck(self):
        """If the speech engine has frozen, abandon it and try the next one."""
        busy_since = self._busy_since
        if busy_since is not None and time.monotonic() - busy_since > STUCK_AFTER_S:
            print("voice: speech engine stopped responding, trying another")
            if self._backends:
                self._backends.pop(0)
            self._start_worker()

    def _work(self, generation):
        """Runs on the background thread: wait for text, speak it, repeat."""
        backend = self._open_backend(generation)
        while backend is not None and generation == self._generation:
            self._busy_since = None
            text, urgent = self._queue.get()
            if generation != self._generation:
                self._queue.put((text, urgent))
                return
            self._busy_since = time.monotonic()
            try:
                backend.speak(text)
            except Exception as exc:  # drivers raise many different error types
                if generation != self._generation:
                    return
                print(f"voice: {backend.name} failed ({exc})")
                self._backends.pop(0)
                self._busy_since = time.monotonic()
                backend = self._open_backend(generation)

    def _open_backend(self, generation):
        """Return the first engine that starts, or None for text only."""
        while self._backends and generation == self._generation:
            try:
                return self._backends[0]()
            except Exception as exc:
                if generation != self._generation:
                    return None
                print(f"voice: {self._backends[0].name} is not available ({exc})")
                self._backends.pop(0)
        if generation == self._generation:
            print("voice: no speech engine found, showing text only")
            self.enabled = False
            self._busy_since = None
        return None
