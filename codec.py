# Module for encoding and decoding messages from string to notes and vice versa
from constants import MIDI_OFFSET

codec_table = {
    "a": 57, # a3 - male a
    "b": 58,
    "c": 59,
    "d": 60,
    "e": 61,
    "f": 62,
    "g": 63,
    "h": 64,
    "i": 65,
    "j": 66,
    "k": 67,
    "l": 68,
    "m": 69,
    "n": 70,
    "o": 71,
    "p": 72,
    "q": 73,
    "r": 74,
    "s": 75,
    "t": 76,
    "u": 77,
    "v": 78,
    "w": 79,
    "x": 80,
    "y": 81,
    "z": 82,
    " ": 83,
    ",": 84,
    ".": 85,
    "?": 86,
    "!": 87,
    "'": 88,
}

inverse_codec_table = {v+MIDI_OFFSET: k for k, v in codec_table.items()}

def encode_to_midi(message: str):
    return [codec_table[char] + MIDI_OFFSET for char in message]

def decode_from_midi(midis):
    message = ''
    for midi_number in midis:
        try:
            message += inverse_codec_table[midi_number]
        except KeyError:
            message += '#' # unknown tone
    return message


