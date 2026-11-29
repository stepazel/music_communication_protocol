import numpy as np
import sounddevice as sd
from codec import encode_to_midi
from tone_midi_converter import tone, silence
from constants import FS, START_MIDI, MESSAGE_TONE_TIME, PAUSE_TIME, BROADCAST_START_TIME


def build_signal(message):
    # start tone, followed by a pause so the receiver can tell where it ends
    tones = [tone(START_MIDI, BROADCAST_START_TIME), silence(PAUSE_TIME)]
    for midi_number in encode_to_midi(message):
        tones.append(tone(midi_number, MESSAGE_TONE_TIME))
        tones.append(silence(PAUSE_TIME))
    return np.concatenate(tones).astype(np.float32)


def broadcast(message):
    """Plays the message and returns how long the broadcast took, in seconds."""
    broadcast_signal = build_signal(message)
    sd.play(broadcast_signal, FS)  # FS must match the rate the tones were generated with
    sd.wait()
    return len(broadcast_signal) / FS


if __name__ == "__main__":
    broadcast(input("Please, input your message (in ASCII): "))
