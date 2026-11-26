import numpy as np
import sounddevice as sd
from codec import encode_to_midi
from tone_midi_converter import tone, T, silence, FS


message = input("Please, input your message (in ASCII):")
tones = [tone(72, T * 2)] # broadcast start tone. C5, 2x length
for midi_number in encode_to_midi(message):
    tones.append(tone(midi_number, T))
    tones.append(silence)


encoded_message_tones = np.concatenate(tones).astype(np.float32)
sd.play(encoded_message_tones)
sd.wait()