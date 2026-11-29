import argparse
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
from codec import encode_to_midi
from tone_midi_converter import tone, silence
from constants import (FS, START_MIDI, MESSAGE_TONE_TIME, PAUSE_TIME, BROADCAST_START_TIME,
                       MESSAGE_GAP)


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


def broadcast_file(path, repeats=1):
    """Two-laptop tests: plays every line of the file in the order run_tests.py expects."""
    text = Path(path).read_text(encoding="utf-8")
    messages = [line.strip() for line in text.splitlines() if line.strip()] * repeats
    for n, message in enumerate(messages, 1):
        try:
            encode_to_midi(message)
        except Exception:
            print(f"[{n}/{len(messages)}] SKIP, codec can't encode it: {message!r}")
            continue  # run_tests.py skips the same lines, so the order stays in sync
        print(f"[{n}/{len(messages)}] {message!r}")
        broadcast(message)
        time.sleep(MESSAGE_GAP)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Without a file, asks for one message to send.")
    parser.add_argument("file", nargs="?", help="text file, one message per line (two-laptop tests)")
    parser.add_argument("--repeats", type=int, default=1, help="must match run_tests.py --repeats")
    args = parser.parse_args()

    if args.file:
        broadcast_file(args.file, args.repeats)
    else:
        broadcast(input("Please, input your message (in ASCII): "))