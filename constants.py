"""Shared protocol parameters for broadcaster and receiver.

Tune MESSAGE_TONE_TIME; everything below it is derived from it.
"""

FS = 48000                  # sample rate, the same for generating, playing and recording
MIDI_OFFSET = 70
START_MIDI = 72 + MIDI_OFFSET            # C5 (scientific pitch notation) = 523.25 Hz

# --- the one knob to tune ---
MESSAGE_TONE_TIME = 0.003    # length of one message tone in seconds

# --- derived timing ---
PAUSE_TIME = MESSAGE_TONE_TIME                  # silence after each tone
BROADCAST_START_TIME = 4 * MESSAGE_TONE_TIME    # start tone, long enough to sync on reliably
END_SILENCE_TIME = max(1.0, 4 * PAUSE_TIME)     # this much silence = end of message
FADE_TIME = min(0.005, MESSAGE_TONE_TIME / 10)  # fade-in/out against pops
MESSAGE_GAP = END_SILENCE_TIME + 1.0            # silence between test messages (two-laptop tests)

# --- derived analysis parameters ---
BLOCKS_PER_TONE = 4                             # receiver reads several blocks per tone
BLOCK = int(FS * MESSAGE_TONE_TIME / BLOCKS_PER_TONE)  # samples per analysis block
BLOCK_TIME = BLOCK / FS                         # the same block in seconds
NFFT = max(16384, BLOCK)                        # zero-padded FFT size, ~3 Hz grid at 48 kHz
