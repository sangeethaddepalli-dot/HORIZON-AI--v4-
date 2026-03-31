"""
HORIZON — AI Operating System Assistant
Entry point: voice/text input → horizon agent → action → spoken response
"""

import sys
import time
import random
import re
import threading
import pyttsx3

import sounddevice as sd
import speech_recognition as sr
import io
import wave

# ── Horizon modules ────────────────────────────────────────────────────────
from horizon.agent import run_agent_loop
from horizon.logger import log

# ══════════════════════════════════════════════════════════════════════════
# Spinner
# ══════════════════════════════════════════════════════════════════════════

class Spinner:
    def __init__(self, message="HORIZON is thinking"):
        self.message = message
        self.frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._spin, daemon=True)

    def _spin(self):
        i = 0
        while not self._stop.is_set():
            sys.stdout.write(f"\r{self.frames[i % len(self.frames)]} {self.message}...")
            sys.stdout.flush()
            time.sleep(0.08)
            i += 1

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *args):
        self._stop.set()
        self._thread.join()
        sys.stdout.write("\r" + " " * (len(self.message) + 10) + "\r")
        sys.stdout.flush()


# ══════════════════════════════════════════════════════════════════════════
# Speech Output
# ══════════════════════════════════════════════════════════════════════════

def speak(text: str):
    """Clean, type-animate, and speak a response. Press any key to interrupt."""
    import msvcrt

    # Strip stray JSON / markdown
    clean = re.sub(r'```.*?```', '', text, flags=re.DOTALL)
    clean = re.sub(r'\[\s*\{.*?\}\s*\]', '', clean, flags=re.DOTALL)
    clean = clean.replace('*', '').replace('`', '').replace('#', '').strip()
    if not clean:
        clean = "Done."

    # ── Typing animation (skippable) ──────────────────────────────────────
    sys.stdout.write("HORIZON: ")
    sys.stdout.flush()
    interrupted = False
    for char in clean:
        # Flush any pending keypresses
        if msvcrt.kbhit():
            msvcrt.getch()          # consume the key
            # Fast-print the rest
            sys.stdout.write(clean[clean.index(char):])
            sys.stdout.flush()
            interrupted = True
            break
        sys.stdout.write(char)
        sys.stdout.flush()
        time.sleep(0.01 if char == ' ' else random.uniform(0.018, 0.04))
    sys.stdout.write('\n')
    sys.stdout.flush()

    # ── TTS in background thread (interruptible) ───────────────────────────
    engine_ref = [None]
    done_event = threading.Event()

    def _tts():
        try:
            eng = pyttsx3.init()
            engine_ref[0] = eng
            voices = eng.getProperty('voices')
            if voices:
                eng.setProperty('voice', voices[0].id)
            eng.setProperty('rate', 180)
            eng.say(clean)
            eng.runAndWait()
        except Exception as e:
            log("warning", f"TTS error: {e}")
        finally:
            done_event.set()

    tts_thread = threading.Thread(target=_tts, daemon=True)
    tts_thread.start()

    # Show skip hint, poll for keypress
    hint = "  [Press any key to stop speaking]"
    sys.stdout.write(hint)
    sys.stdout.flush()

    while not done_event.wait(timeout=0.05):
        if msvcrt.kbhit():
            msvcrt.getch()          # consume the key
            eng = engine_ref[0]
            if eng:
                try:
                    eng.stop()
                except Exception:
                    pass
            break

    # Clear hint line
    sys.stdout.write('\r' + ' ' * len(hint) + '\r')
    sys.stdout.flush()

    tts_thread.join(timeout=0.5)


# ══════════════════════════════════════════════════════════════════════════
# Voice Input
# ══════════════════════════════════════════════════════════════════════════

def listen_for_command(duration: int = 5, fs: int = 16000) -> str:
    """Record microphone input and transcribe via Google Speech API."""
    print(f"\n🎤 Recording for {duration} seconds... Speak now!")
    try:
        recording = sd.rec(int(duration * fs), samplerate=fs, channels=1, dtype='int16')
        sd.wait()

        print("⏳ Processing speech...")
        wav_io = io.BytesIO()
        with wave.open(wav_io, 'wb') as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(fs)
            wf.writeframes(recording.tobytes())
        wav_io.seek(0)

        r = sr.Recognizer()
        with sr.AudioFile(wav_io) as source:
            audio_data = r.record(source)
            return r.recognize_google(audio_data)

    except sr.UnknownValueError:
        return ""
    except Exception as e:
        log("error", f"Voice input error: {e}")
        return ""


# ══════════════════════════════════════════════════════════════════════════
# Main Loop
# ══════════════════════════════════════════════════════════════════════════

def main():
    speak("HORIZON online. How can I help?")
    context_messages = None

    while True:
        print("\n---")
        mode = input("[Press ENTER to Talk] or [Type your command]: ").strip()

        if mode.lower() in ("exit", "bye", "quit"):
            speak("Shutting down. See you.")
            break

        if mode == "":
            command = listen_for_command(duration=5)
            if not command:
                print("Could not hear anything clearly.")
                continue
            print(f"You said: {command}")
        else:
            command = mode

        log("info", f"User: {command}")

        with Spinner():
            reply, context_messages = run_agent_loop(command, context_messages)

        # Trim context to prevent token overflow (keep system prompt + last 8 turns)
        if context_messages and len(context_messages) > 10:
            context_messages = [context_messages[0]] + context_messages[-8:]

        speak(reply)
        log("info", f"HORIZON: {reply[:100]}")


if __name__ == "__main__":
    main()