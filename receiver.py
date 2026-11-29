import time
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
min_bin = int(MIN_FREQ * NFFT / FS)
tone_blocks = max(1, int(MIN_FILL * MESSAGE_TONE_TIME / BLOCK_TIME))
start_blocks = max(1, int(MIN_FILL * BROADCAST_START_TIME / BLOCK_TIME))


def freq_to_midi(f):
    """Inverse of the MIDI formula. Returns a float, e.g. 72.1 = C5 + 10 cents."""
    return 69 + 12 * np.log2(f / 440)


def read_block(stream):
    """Reads one block. Returns (midi, rms) with midi as an unrounded float, or None for silence."""
    data, _ = stream.read(BLOCK)
    x = data[:, 0]
    rms = float(np.sqrt(np.mean(x ** 2)))
    if rms < MIN_RMS:
        return None

    spectrum = np.abs(np.fft.rfft(x * window, n=NFFT))  # zero-padded for a finer grid
    spectrum[:min_bin] = 0
    k = int(np.argmax(spectrum))
    if k == 0:
        return None

    offset = 0.0
    if min_bin < k < len(spectrum) - 1:
        # parabolic interpolation on log magnitudes refines the peak between FFT bins
        a, b, c = np.log(spectrum[k - 1:k + 2] + 1e-12)
        denom = a - 2 * b + c
        if denom != 0:
            offset = 0.5 * (a - c) / denom
    return freq_to_midi((k + offset) * FS / NFFT), rms


def summarize_run(run):
    """Turns a run of (midi, rms) blocks into one received tone (majority vote)."""
    rounded = [round(m) for m, _ in run]
    winner, votes = Counter(rounded).most_common(1)[0]
    agreeing = [m for m, _ in run if round(m) == winner]
    return {
        "midi": winner,                              # decided MIDI number
        "midi_est": float(np.median(agreeing)),      # precise pitch estimate, for cents error
        "blocks": len(run),                          # how many loud blocks the tone covered
        "agreement": votes / len(run),               # share of blocks that voted for the winner
        "rms": float(np.mean([r for _, r in run])),  # mean loudness
    }


def receive_detailed(ready=None, start_timeout=10.0, max_time=float("inf"), verbose=False):
    """Listens for one message and returns everything the receiver saw.

    ready:         optional threading.Event, set as soon as the microphone is listening
    start_timeout: give up if no start tone comes within this many seconds
    max_time:      stop listening after this many seconds in total, e.g. when background
                   noise is louder than MIN_RMS and the end-of-message silence never comes

    Returns a dict: synced, timed_out, t_sync (time.perf_counter() when the start tone
    was recognised), tones (list of dicts), midis, text, decode_error.
    """
    log = print if verbose else (lambda *args, **kwargs: None)
    result = {"synced": False, "timed_out": False, "t_sync": None, "tones": [], "midis": [],
              "text": None, "decode_error": None}
    listened = 0.0

    with sd.InputStream(samplerate=FS, channels=1, blocksize=BLOCK) as stream:
        if ready is not None:
            ready.set()

        def next_block():
            nonlocal listened
            listened += BLOCK_TIME
            if listened > max_time:
                raise TimeoutError
            return read_block(stream)

        try:
            # 1) wait for the start tone
            run = 0
            while run < start_blocks:
                if listened > start_timeout:
                    log("No start tone heard.")
                    return result
                block = next_block()
                run = run + 1 if block is not None and round(block[0]) == START_MIDI else 0
            result["synced"] = True
            result["t_sync"] = time.perf_counter()

            # skip the rest of the start tone, up to the pause after it
            while next_block() is not None:
                pass
            log(f"Heard start tone (MIDI {START_MIDI}). Let's receive the message!")

            # 2) each tone = a run of loud blocks between silences
            current_run = []
            silent_time = 0.0
            while silent_time < END_SILENCE_TIME:
                block = next_block()
                if block is not None:
                    current_run.append(block)
                    silent_time = 0.0
                    continue

                silent_time += BLOCK_TIME
                if len(current_run) >= tone_blocks:
                    received = summarize_run(current_run)
                    result["tones"].append(received)
                    log(f"Tone: MIDI {received['midi']}  ({received['blocks']} blocks, "
                        f"{received['agreement']:.0%} agree)")
                current_run = []  # too-short runs are noise and get dropped
            log("Silence. Terminating.")
        except TimeoutError:
            result["timed_out"] = True
            log(f"Gave up after {max_time} s (no end-of-message silence).")

    result["midis"] = [t["midi"] for t in result["tones"]]
    try:
        result["text"] = decode_from_midi(result["midis"])
    except Exception as e:  # e.g. garbage the codec can't decode
        result["decode_error"] = repr(e)
    return result


def receive(ready=None, start_timeout=10.0, max_time=float("inf"), verbose=True):
    """Listens for one message and returns the decoded text (None if nothing was received)."""
    return receive_detailed(ready, start_timeout, max_time, verbose)["text"]


if __name__ == "__main__":
    print(f"Received message: {receive(start_timeout=float('inf'))}")
