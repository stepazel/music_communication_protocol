from collections import Counter

import numpy as np
import sounddevice as sd
from codec import decode_from_midi
from constants import (FS, START_MIDI, BLOCK, BLOCK_TIME, NFFT,
                       MESSAGE_TONE_TIME, BROADCAST_START_TIME, END_SILENCE_TIME)

MIN_RMS = 0.01     # loudness threshold; depends on your mic and speaker volume
MIN_FILL = 0.6     # a tone counts if at least this fraction of its expected blocks was heard
MIN_FREQ = 100     # ignore anything below this (DC offset, mains hum)

window = np.hanning(BLOCK)
tone_blocks = max(1, int(MIN_FILL * MESSAGE_TONE_TIME / BLOCK_TIME))
start_blocks = max(1, int(MIN_FILL * BROADCAST_START_TIME / BLOCK_TIME))


def freq_to_midi(f):
    """Inverse of the MIDI formula, rounded to the nearest semitone."""
    return round(69 + 12 * np.log2(f / 440))


def read_block(stream):
    """Reads one block. Returns the detected MIDI number, or None for silence."""
    data, _ = stream.read(BLOCK)
    x = data[:, 0]
    if np.sqrt(np.mean(x ** 2)) < MIN_RMS:
        return None
    spectrum = np.abs(np.fft.rfft(x * window, n=NFFT))  # zero-padded for a finer grid
    spectrum[:int(MIN_FREQ * NFFT / FS)] = 0
    f = np.argmax(spectrum) * FS / NFFT
    return freq_to_midi(f)


def receive(ready=None, start_timeout=10.0, verbose=True):
    """Listens for one message and returns the decoded text.

    ready:         optional threading.Event, set as soon as the microphone is listening
    start_timeout: give up (return None) if no start tone comes within this many seconds
    """
    log = print if verbose else (lambda *args, **kwargs: None)

    with sd.InputStream(samplerate=FS, channels=1, blocksize=BLOCK) as stream:
        if ready is not None:
            ready.set()

        # 1) wait for the start tone
        run = 0
        waited = 0.0
        while run < start_blocks:
            if waited > start_timeout:
                log("No start tone heard.")
                return None
            run = run + 1 if read_block(stream) == START_MIDI else 0
            waited += BLOCK_TIME

        # skip the rest of the start tone, up to the pause after it
        while read_block(stream) is not None:
            pass
        log(f"Heard start tone (MIDI {START_MIDI}). Let's receive the message!")

        # 2) each tone = a run of loud blocks between silences
        captured_midis = []
        current_run = []
        silent_time = 0.0
        while silent_time < END_SILENCE_TIME:
            midi = read_block(stream)
            if midi is not None:
                current_run.append(midi)
                silent_time = 0.0
                continue

            silent_time += BLOCK_TIME
            if len(current_run) >= tone_blocks:
                winner = Counter(current_run).most_common(1)[0][0]  # majority vote
                captured_midis.append(winner)
                log(f"Tone: MIDI {winner}  (blocks: {current_run})")
            current_run = []  # too-short runs are noise and get dropped

    log("Silence. Terminating.")
    return decode_from_midi(captured_midis)


if __name__ == "__main__":
    print(f"Received message: {receive(start_timeout=float('inf'))}")
