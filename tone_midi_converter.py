import numpy as np
from constants import FS, FADE_TIME


def midi_to_freq(midi_num):
    """MIDI formula: 69 = A4 (440 Hz), equal temperament => 1 semitone = 2 ** (1/12)."""
    return 440 * 2 ** ((midi_num - 69) / 12)


def tone(midi_num, tone_length, volume=0.3):
    t = np.arange(int(FS * tone_length)) / FS
    s = volume * np.sin(2 * np.pi * midi_to_freq(midi_num) * t)  # signal
    fade = int(FADE_TIME * FS)  # a short fade-in/out prevents pops
    if fade > 0:
        s[:fade] *= np.linspace(0, 1, fade)
        s[-fade:] *= np.linspace(1, 0, fade)
    return s


def silence(length):
    return np.zeros(int(FS * length))
