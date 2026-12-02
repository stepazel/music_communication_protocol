"""Loopback over one full-duplex stream: output cabled back into an input of the same interface.

macOS can refuse to open a separate input and output stream on the same device
(PaMacCore error -10863). A single sd.Stream opens both directions at once.

Usage (one message): python duplex.py
Tests:               python run_tests.py sentences.txt --loopback
"""
import queue
import threading

import numpy as np
import sounddevice as sd
from constants import FS

DEVICE = "Scarlett"       # part of the interface's name, e.g. "Scarlett"; None = default devices
INPUT_CHANNEL = 1         # which input the cable goes into: 0 = input 1, 1 = input 2, ...


class DuplexStream:
    """Plays and records at the same time. Its read() works like sd.InputStream.read()."""

    def __init__(self, device=DEVICE, input_channel=INPUT_CHANNEL):
        self._input_channel = input_channel
        self._recorded = queue.Queue()                 # input blocks from the audio callback
        self._pending = np.zeros(0, dtype=np.float32)  # recorded samples not read yet
        self._signal = None                            # what is being played, if anything
        self._pos = 0
        self._lock = threading.Lock()
        self._played = threading.Event()
        self._stream = sd.Stream(samplerate=FS, device=device, dtype="float32",
                                 channels=(input_channel + 1, 1), callback=self._callback)

    def _callback(self, indata, outdata, frames, time, status):
        self._recorded.put(indata[:, self._input_channel].copy())
        with self._lock:
            if self._signal is None:
                outdata.fill(0)
                return
            chunk = self._signal[self._pos:self._pos + frames]
            self._pos += len(chunk)
            outdata[:len(chunk), 0] = chunk
            outdata[len(chunk):] = 0
            if self._pos >= len(self._signal):
                self._signal = None
                self._played.set()

    def read(self, frames):
        """Returns (data of shape (frames, 1), overflowed), like sd.InputStream.read()."""
        while len(self._pending) < frames:
            try:
                block = self._recorded.get(timeout=5)
            except queue.Empty:
                raise RuntimeError("the duplex stream stopped delivering audio") from None
            self._pending = np.concatenate([self._pending, block])
        data, self._pending = self._pending[:frames], self._pending[frames:]
        return data[:, None], False

    def play(self, signal):
        """Plays the signal, blocks until it has been played, returns its duration in seconds."""
        with self._lock:
            self._signal = np.asarray(signal, dtype=np.float32)
            self._pos = 0
            self._played.clear()
        self._played.wait()
        return len(signal) / FS

    def __enter__(self):
        self._stream.start()
        return self

    def __exit__(self, *exc):
        self._stream.stop()
        self._stream.close()


if __name__ == "__main__":
    from broadcaster import build_signal
    from receiver import receive

    message = input("Please, input your message (in ASCII): ")
    with DuplexStream() as duplex:
        listener = threading.Thread(target=lambda: print(f"Received message: "
                                                         f"{receive(stream=duplex)}"))
        listener.start()
        duplex.play(build_signal(message))
        listener.join()
