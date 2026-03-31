import sounddevice as sd
from scipy.io.wavfile import write
import speech_recognition as sr
import numpy as np

def test_audio():
    fs = 16000
    duration = 3
    print("Listening for 3 seconds...")
    try:
        recording = sd.rec(int(duration * fs), samplerate=fs, channels=1, dtype='int16')
        sd.wait()
        write('test.wav', fs, recording)
        print("Audio saved. Transcribing...")

        r = sr.Recognizer()
        with sr.AudioFile('test.wav') as source:
            audio_data = r.record(source)
            text = r.recognize_google(audio_data)
            print("Google Speech-to-Text thinks you said:", text)
            
    except sr.UnknownValueError:
        print("Could not understand audio.")
    except Exception as e:
        print("Error:", e)

if __name__ == "__main__":
    test_audio()
