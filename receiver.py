import time
from collections import Counter
from contextlib import nullcontext

import numpy as np
import sounddevice as sd
from codec import decode_from_midi
from constants import (FS, START_MIDI, BLOCK, BLOCK_TIME, NFFT,
                       MESSAGE_TONE_TIME, BROADCAST_START_TIME, END_SILENCE_TIME)

INPUT_CHANNEL = 1    # which input of the device to listen on: 0 = input 1, 1 = input 2, ...
MIN_RMS = 0.001       # absolute loudness threshold used while waiting for the start tone
SILENCE_RATIO = 0.1  # after the start tone: a block is silence below 10 % of the start tone's RMS
MIN_FILL = 0.6     # a tone counts if at least this fraction of its expected blocks was heard
MIN_FREQ = 100     # ignore anything below this (DC offset, mains hum)

window = np.hanning(BLOCK)
min_bin = int(MIN_FREQ * NFFT / FS)
tone_blocks = max(1, int(MIN_FILL * MESSAGE_TONE_TIME / BLOCK_TIME))
start_blocks = max(1, int(MIN_FILL * BROADCAST_START_TIME / BLOCK_TIME))


def freq_to_midi(f):
    """Inverse of the MIDI formula. Returns a float, e.g. 72.1 = C5 + 10 cents."""
    return 69 + 12 * np.log2(f / 440)


def read_block(stream, threshold=MIN_RMS):
    """Reads one block. Returns (midi, rms) with midi as an unrounded float, or None for silence."""
    data, _ = stream.read(BLOCK)
    x = data[:, -1] - np.mean(data[:, -1])  # last column = INPUT_CHANNEL; remove DC offset
    rms = float(np.sqrt(np.mean(x ** 2)))
    if rms < threshold:
        return None

    spectrum = np.abs(np.fft.rfft(x * window, n=NFFT))  # zero-padded for a finer grid
    spectrum[:min_bin] = 0
    k = int(np.argmax(spectrum))
    if k <= min_bin + 1:
        return None  # strongest energy lies below MIN_FREQ: hum, DC, thumps, not a tone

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


def receive_detailed(ready=None, start_timeout=10.0, max_time=float("inf"), verbose=False,
                     stream=None, end_silence=END_SILENCE_TIME):
    """Listens for one message and returns everything the receiver saw.

    ready:         optional threading.Event, set as soon as the microphone is listening
    start_timeout: give up if no start tone comes within this many seconds
    max_time:      stop listening after this many seconds in total, e.g. when background
                   noise is louder than MIN_RMS and the end-of-message silence never comes
    stream:        optional already-open stream to read from (e.g. duplex.DuplexStream);
                   by default a new input stream on the default input device is opened
    end_silence:   this much silence (seconds) ends the message

    Returns a dict: synced, timed_out, t_sync (time.perf_counter() when the start tone
    was recognised), tones (list of dicts), midis, text, decode_error.
    """
    log = print if verbose else (lambda *args, **kwargs: None)
    result = {"synced": False, "timed_out": False, "t_sync": None, "tones": [], "midis": [],
              "text": None, "decode_error": None}
    listened = 0.0

    # open channels up to INPUT_CHANNEL; read_block takes the last one
    own_stream = sd.InputStream(samplerate=FS, channels=INPUT_CHANNEL + 1) if stream is None else None
    with own_stream if own_stream is not None else nullcontext(stream) as stream:
        if ready is not None:
            ready.set()

        threshold = MIN_RMS

        def next_block():
            nonlocal listened
            listened += BLOCK_TIME
            if listened > max_time:
                raise TimeoutError
            return read_block(stream, threshold)

        try:
            # 1) wait for the start tone
            start_rms = []
            while len(start_rms) < start_blocks:
                if listened > start_timeout:
                    log("No start tone heard.")
                    return result
                block = next_block()
                if block is not None and round(block[0]) == START_MIDI:
                    start_rms.append(block[1])
                else:
                    start_rms = []
            result["synced"] = True
            result["t_sync"] = time.perf_counter()

            # from now on silence is relative to how loud the start tone arrived,
            # so echoes, tails and noise well below the signal don't count as tones
            threshold = max(MIN_RMS, SILENCE_RATIO * float(np.median(start_rms)))
            result["silence_threshold"] = threshold

            # skip the rest of the start tone, up to the pause after it
            while next_block() is not None:
                pass
            log(f"Heard start tone (MIDI {START_MIDI}), silence threshold {threshold:.4f} RMS. "
                f"Let's receive the message!")

            # 2) each tone = a run of loud blocks between silences
            current_run = []
            silent_time = 0.0
            while silent_time < end_silence:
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


def receive(ready=None, start_timeout=10.0, max_time=float("inf"), verbose=True, stream=None):
    """Listens for one message and returns the decoded text (None if nothing was received)."""
    return receive_detailed(ready, start_timeout, max_time, verbose, stream)["text"]


if __name__ == "__main__":
    print(f"Received message: {receive(start_timeout=float('inf'))}")
