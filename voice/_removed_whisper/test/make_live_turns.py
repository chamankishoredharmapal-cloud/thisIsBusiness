"""Writes the spoken turns for the live multi-bill window test (Windows TTS) to test\\audio\\live\\*.wav."""
import os
import subprocess

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio", "live")
os.makedirs(D, exist_ok=True)
TURNS = {
    "b1": "Create a sale for VT Lakshmi Silks in rajulu. Two VT silk sarees at fifteen hundred each, and three VT cotton "
          "towels at 120 each. Received 1000 in cash.",
    "ok": "Confirm.",
    "next": "Create the next bill.",
    "disc": "Discard the previous bill.",
    "b2": "Sale for VT Kumar Textiles in rajulu. One VT dhoti at 350, two sample items at 100, one VT silk saree premium "
          "at 3000, four VT cotton towels at 120, and one VT silk saree at 1500. No payment received.",
    "b3": "Sale for VT Lakshmi in rajulu, five sample items at 100.",
    "n2": "Number two.",
    "q6": "Change quantity to 6.",
    "b4": "Sale for ramraju in ranilu, one sample item at 100.",
}
for k, t in TURNS.items():
    p = os.path.join(D, k + ".wav")
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    "$s.Rate=0; $s.SetOutputToWaveFile($env:VV_OUT); $s.Speak($env:VV_SAY); $s.Dispose()"],
                   env={**os.environ, "VV_SAY": t, "VV_OUT": p}, check=True)
print(sorted(os.listdir(D)))
