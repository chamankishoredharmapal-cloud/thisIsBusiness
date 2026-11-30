"""Spoken turns (Windows TTS) for the live agent test -> test\\audio\\agent\\NN.wav. Prints the order file."""
import os
import subprocess

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio", "agent")
os.makedirs(D, exist_ok=True)
TURNS = [
    "Create a bill for VT Lakshmi.",
    "One.",
    "Two VT silk sarees at 1500.",
    "Actually three.",
    "No, make that four.",
    "And two VT dhotis at 350.",
    "Remove the second one.",
    "No wait, put it back.",
    "Receive 500.",
    "Actually no payment.",
    "Okay.",
    "Next bill.",
    "Discard.",
    "VT Kumar Textiles, two sample items at 100 and three VT cotton towels at 120.",
    "Change quantity to six.",
    "Two.",
    "Okay.",
    "Next bill.",
    "Discard.",
]
paths = []
for i, t in enumerate(TURNS):
    p = os.path.join(D, f"{i:02d}.wav")
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    "$s.Rate=0; $s.SetOutputToWaveFile($env:VV_OUT); $s.Speak($env:VV_SAY); $s.Dispose()"],
                   env={**os.environ, "VV_SAY": t, "VV_OUT": p}, check=True)
    paths.append(p)
open(os.path.join(D, "order.txt"), "w").write(";".join(paths))
print(len(paths), "turns")
