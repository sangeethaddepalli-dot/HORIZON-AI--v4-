import pyttsx3
import os
from fuzzywuzzy import fuzz
import datetime
import random

def speak(text):
    print("JARVIS:", text)
    
    engine = pyttsx3.init()
    voices = engine.getProperty('voices')
    engine.setProperty('voice', voices[0].id)
    engine.setProperty('rate', 170)

    engine.say(text)
    engine.runAndWait()

def open_app(command):
    apps = {
        "notepad": "notepad",
        "calculator": "calc",
        "chrome": "start chrome",
        "youtube": "start https://www.youtube.com",
        "google": "start https://www.google.com"
    }

    for app in apps:
        if fuzz.partial_ratio(command, app) > 70:
            speak(f"Opening {app}")
            os.system(apps[app])
            return True

    return False

def smart_reply(command):
    if "how are you" in command:
        return random.choice([
            "I'm functioning perfectly, as always.",
            "All systems operational.",
            "Doing great, Sangeeth. What about you?"
        ])

    elif "who made you" in command:
        return "I was built by Sangeeth."

    elif "what can you do" in command:
        return "I can open apps, talk with you, and soon I will become much smarter."

    elif "hello" in command:
        return "Hello! How can I help you?"

    return None

def jarvis():
    speak("Hello Sangeeth, I am online.")

    while True:
        command = input("You: ").lower()

        # App control
        if "open" in command:
            if not open_app(command):
                speak("I couldn't find that application.")
            continue

        # Time
        if "time" in command:
            time = datetime.datetime.now().strftime("%H:%M")
            speak(f"The time is {time}")
            continue

        # Exit
        if "exit" in command or "bye" in command:
            speak("Goodbye Sangeeth")
            break

        # Smart replies
        reply = smart_reply(command)
        if reply:
            speak(reply)
        else:
            speak("I'm still learning. But I will get smarter soon.")

if __name__ == "__main__":
    jarvis()