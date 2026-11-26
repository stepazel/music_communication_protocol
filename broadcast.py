import numpy as np
import sounddevice as sd
from codec import encode_to_midi

FS = 44100
T = 0.5 # tone length in s
silence = np.zeros(int(FS * T))

def tone(midi_num, tone_length, volume=0.3): # AI generated. Works.
    f = 440 * 2 ** ((midi_num - 69) / 12) # midi vzorec, 69 je komorni a1 (440 hz), temperovane ladeni => 1 pulton = 2 ** (1/12)
    t = np.arange(int(FS * tone_length)) / FS
    s = volume * np.sin(2 * np.pi * f * t) # signal
    fade = int(0.01 * FS) # we need a simple fade in order to prevent pops
    s[:fade] *= np.linspace(0, 1, fade)
    s[-fade:] *= np.linspace(1, 0, fade)
    return s

message = input("Please, input your message (in ASCII):")
tones = [tone(84, T * 2)] # broadcast start tone. C5, 2x length
for midi_number in encode_to_midi(message):
    tones.append(tone(midi_number, T))
    tones.append(silence)


encoded_message_tones = np.concatenate(tones).astype(np.float32)
sd.play(encoded_message_tones, FS)
sd.wait()