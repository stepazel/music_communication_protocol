import numpy as np
import sounddevice as sd
from codec import decode_from_midi

FS = 48000
BLOCK = 8192                        # ~0.17 s, FFT resolution ~5.4 Hz
TARGET_MIDI = 72                    # C5 (scientific pitch notation) = 523.25 Hz
BROADCAST_START_TIME = 1.0          # how long the tone must last, in seconds
MIN_RMS = 0.01                      # loudness threshold to ignore background noise
MESSAGE_TONE_TIME = 0.5
window = np.hanning(BLOCK)

print(sd.query_devices())

# FUNGUJE. Ted je to potreba zparametrizovat. Konkretne MESSAGE_TONE_TIME.
# Bude to konstanta spolecna pro broadcast i receive
#
def freq_to_midi(f):
    """Inverse of the MIDI formula. Returns a float, e.g. 72.1 = C5 + 10 cents."""
    return round(69 + 12 * np.log2(f / 440))

held = 0.0
with sd.InputStream(samplerate=FS, channels=1, blocksize=BLOCK) as stream:
    while held < BROADCAST_START_TIME:
        data, _ = stream.read(BLOCK)
        x = data[:, 0]
        if np.sqrt(np.mean(x ** 2)) < MIN_RMS:  # too quiet, reset
            held = 0.0
            continue
        spectrum = np.abs(np.fft.rfft(x * window))
        f = np.argmax(spectrum) * FS / BLOCK
        if f > 0 and abs(freq_to_midi(f) - TARGET_MIDI) < 0.5:  # within ±50 cents
            held += BLOCK / FS
        else:
            held = 0.0

    print(f"Heard MIDI {TARGET_MIDI} for {BROADCAST_START_TIME} s!")
    print("Let's receive the message!")

    held = 0.0
    last_midi = 0
    captured_midis = []
    silence_count = 0
    while True:
        if silence_count >= 10:
            print("Silence. Terminating.")
            break

        if held >= MESSAGE_TONE_TIME:
            print(f'Held {last_midi} for {held} s!')
            captured_midis.append(last_midi)
            held = 0.0
            last_midi = 0
            silence_count = 0
            continue

        data, _ = stream.read(BLOCK)
        x = data[:, 0]
        if np.sqrt(np.mean(x ** 2)) < MIN_RMS:  # too quiet, reset
            silence_count += 1
            held = 0.0
            continue

        spectrum = np.abs(np.fft.rfft(x * window))
        f = np.argmax(spectrum) * FS / BLOCK
        midi = freq_to_midi(f)
        if f > 0: #and abs(freq_to_midi(f) - TARGET_MIDI) < 0.5:  # within ±50 cents
            held += BLOCK / FS
            last_midi = midi
        else:
            held = 0.0


    print(f"Received message {decode_from_midi(captured_midis)}")

