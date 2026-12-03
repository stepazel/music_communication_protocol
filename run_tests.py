"""Sends lines of a text file through broadcaster -> receiver and measures the protocol.

Usage:
    python run_tests.py sentences.txt [--repeats 3] [--conditions "desk, 50 cm, quiet"] [--out results]

Loopback cable on one interface: add --loopback (one full-duplex stream, see duplex.py).

A person plays the messages (e.g. on a piano into the computer's input): add --human.
The notes to play are printed before each message; the receiver waits as long as it takes.

Two laptops: start this first with --listen-only, then on the other laptop
    python broadcaster.py sentences.txt [--repeats 3]
with the same file, the same --repeats and the same constants.py.

Every message appends rows to two CSV files in the output directory:
    runs.csv     one row per message: bit rates, goodput, latency, error counts, ...
    symbols.csv  one row per aligned tone: sent vs received MIDI, pitch error in cents, ...

Change MESSAGE_TONE_TIME in constants.py between sessions; it is stored with every row.
"""
import argparse
import textwrap
import csv
import math
import statistics
import threading
import time
from collections import Counter
from contextlib import nullcontext
from pathlib import Path

from broadcaster import broadcast, build_signal
import sounddevice as sd
from codec import encode_to_midi
from duplex import DuplexStream
from constants import (BLOCK_TIME, BLOCKS_PER_TONE, END_SILENCE_TIME, FS, MESSAGE_GAP,
                       MESSAGE_TONE_TIME, PAUSE_TIME, START_MIDI)
from receiver import receive_detailed, start_blocks

PAUSE_BETWEEN_RUNS = 1.0  # seconds; lets room echo die down before the next message
START_TIMEOUT = 10.0      # seconds the receiver waits for the start tone
ALPHABET_SIZE = None      # distinct tones the codec uses; None = detect from the codec
CHARSET_SIZE = None       # distinct characters the codec can send; None = detect from the codec

RUN_FIELDS = [
    "run_id", "conditions", "tone_time", "pause_time", "message", "received",
    "n_chars", "n_symbols", "synced", "timed_out", "exact",
    "char_substitutions", "char_deletions", "char_insertions", "char_error_rate", "char_accuracy",
    "symbol_substitutions", "symbol_deletions", "symbol_insertions", "symbol_error_rate",
    "duration_s", "latency_s", "decode_wait_s",
    "bits_per_symbol", "gross_bitrate_bps", "effective_bitrate_bps", "payload_bitrate_bps",
    "goodput_bps", "goodput_chars_s",
    "mean_abs_cents", "max_abs_cents", "mean_blocks_per_tone", "min_blocks_per_tone",
    "decode_error",
]
SYMBOL_FIELDS = [
    "run_id", "conditions", "tone_time", "op", "sent_midi", "received_midi",
    "cents_error", "blocks", "expected_blocks", "agreement", "rms",
]


def detect_alphabet_size():
    """Counts the distinct MIDI numbers the codec produces for ASCII text."""
    midis = set()
    for code in range(128):
        try:
            midis.update(encode_to_midi(chr(code)))
        except Exception:
            pass  # characters the codec can't encode don't count
    try:
        midis.update(encode_to_midi("".join(chr(c) for c in range(32, 127))))
    except Exception:
        pass
    return len(midis)


def detect_charset_size():
    """Counts the ASCII characters the codec can encode (those it doesn't raise an error for)."""
    count = 0
    for code in range(128):
        try:
            encode_to_midi(chr(code))
            count += 1
        except Exception:
            pass
    return count


def align(sent, received):
    """Levenshtein alignment of two sequences.

    Returns a list of (op, i, j): op is "match", "sub", "del" (missing in received)
    or "ins" (extra in received); i / j index into sent / received, None where missing.
    """
    n, m = len(sent), len(received)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if sent[i - 1] == received[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)

    ops = []
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and d[i][j] == d[i - 1][j - 1] + (sent[i - 1] != received[j - 1]):
            ops.append(("match" if sent[i - 1] == received[j - 1] else "sub", i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i > 0 and d[i][j] == d[i - 1][j] + 1:
            ops.append(("del", i - 1, None))
            i -= 1
        else:
            ops.append(("ins", None, j - 1))
            j -= 1
    return ops[::-1]


def count_ops(ops):
    c = Counter(op for op, _, _ in ops)
    return c["match"], c["sub"], c["del"], c["ins"]


def run_one(message, loopback=False):
    """Receiver in a background thread, broadcast in this one. Returns (rx, duration, latency).

    loopback: play and record through one full-duplex stream (duplex.py) instead of
              two separate streams.
    """
    result = {"rx": None}
    ready = threading.Event()
    expected = len(build_signal(message)) / FS + END_SILENCE_TIME
    max_time = START_TIMEOUT + 2 * expected  # safety net so a noisy room can't hang the test

    with DuplexStream() if loopback else nullcontext() as duplex:
        def listen():
            try:
                result["rx"] = receive_detailed(ready=ready, start_timeout=START_TIMEOUT,
                                                max_time=max_time, stream=duplex)
            except Exception as e:
                print(f"    receiver error: {e!r}")
            finally:
                result["t_done"] = time.perf_counter()
                ready.set()  # never leave the main thread waiting

        listener = threading.Thread(target=listen, daemon=True)
        listener.start()
        ready.wait()  # broadcast only once the receiver is listening
        t_start = time.perf_counter()
        duration = duplex.play(build_signal(message)) if loopback else broadcast(message)
        listener.join()
    return result["rx"], duration, result["t_done"] - t_start


def listen_one(message, first):
    """Two-laptop mode: only listens, the other laptop plays the same file in the same order.

    Returns (rx, duration, latency). Duration is computed from the shared constants;
    latency is estimated from the moment the start tone was recognised.
    """
    duration = len(build_signal(message)) / FS
    if first:
        start_timeout = float("inf")  # waits until you start the broadcaster
    else:
        # after this the message was missed and the next one is about to start,
        # so give up on this one instead of mistaking the next message for it
        start_timeout = MESSAGE_GAP - END_SILENCE_TIME + duration + MESSAGE_GAP / 2
    max_time = start_timeout + 2 * (duration + END_SILENCE_TIME)

    rx = receive_detailed(start_timeout=start_timeout, max_time=max_time)
    t_done = time.perf_counter()
    if rx["t_sync"] is None:
        return rx, duration, float("nan")
    # the start tone began roughly start_blocks blocks before it was recognised
    return rx, duration, t_done - rx["t_sync"] + start_blocks * BLOCK_TIME


NOTE_NAMES = ["c", "cis", "d", "dis", "e", "f", "fis", "g", "gis", "a", "ais", "h"]


def note_name(midi):
    """MIDI number -> Czech (Helmholtz) note name: 60 -> c1, 72 -> c2, 48 -> c, 36 -> C."""
    name, octave = NOTE_NAMES[midi % 12], midi // 12 - 1  # octave in scientific notation
    if octave >= 4:
        return f"{name}{octave - 3}"         # one-line octave and up: c1, c2, ...
    if octave == 3:
        return name                          # small octave: c ... h
    if octave == 2:
        return name.capitalize()             # great octave: C ... H
    return name.capitalize() + "₁₂"[1 - octave]  # contra C₁, subcontra A₂


def listen_human(message, sent_midis, end_silence):
    """A person plays the message: prints the notes to play and waits as long as it takes.

    Returns (rx, duration, latency). Duration is the real playing time, from the start of
    the start tone to the end of the last note, so the bit rates reflect the player.
    """
    notes = [note_name(m) for m in sent_midis]
    print(f"\nPlay {len(notes)} notes. Hold {note_name(START_MIDI)} for ~0.5 s, release, then "
          f"(no sustain pedal, short gaps, at most {end_silence:g} s pause):")
    print(textwrap.indent(textwrap.fill("  ".join(notes), 100), "    "))
    out_of_range = [note_name(m) for m in sent_midis if not 21 <= m <= 108]
    if out_of_range:
        print(f"  WARNING: notes outside the piano range (A₂–c5): {', '.join(out_of_range)}")

    rx = receive_detailed(start_timeout=float("inf"), end_silence=end_silence)
    t_done = time.perf_counter()
    if rx["t_sync"] is None:
        return rx, float("nan"), float("nan")
    t_start = rx["t_sync"] - start_blocks * BLOCK_TIME  # the start tone began about this early
    return rx, (t_done - end_silence) - t_start, t_done - t_start


def evaluate(run_id, conditions, message, sent_midis, rx, duration, latency,
             bits_per_symbol, bits_per_char):
    """Computes one runs.csv row and the symbols.csv rows for a single message."""
    rx = rx or {}
    received_text = rx.get("text") or ""
    tones = rx.get("tones", [])
    received_midis = [t["midi"] for t in tones]
    n_chars, n_symbols = len(message), len(sent_midis)

    c_ok, c_sub, c_del, c_ins = count_ops(align(message, received_text))
    symbol_ops = align(sent_midis, received_midis)
    _, s_sub, s_del, s_ins = count_ops(symbol_ops)
    cer = (c_sub + c_del + c_ins) / n_chars

    symbol_rows = []
    for op, i, j in symbol_ops:
        sent = sent_midis[i] if i is not None else None
        tone = tones[j] if j is not None else None
        reference = sent if sent is not None else (tone["midi"] if tone else None)
        symbol_rows.append({
            "run_id": run_id, "conditions": conditions, "tone_time": MESSAGE_TONE_TIME,
            "op": op, "sent_midi": sent,
            "received_midi": tone["midi"] if tone else None,
            "cents_error": round((tone["midi_est"] - reference) * 100, 1) if tone else None,
            "blocks": tone["blocks"] if tone else None,
            "expected_blocks": BLOCKS_PER_TONE,
            "agreement": round(tone["agreement"], 3) if tone else None,
            "rms": round(tone["rms"], 4) if tone else None,
        })

    matched_cents = [abs(r["cents_error"]) for r in symbol_rows if r["op"] == "match"]
    blocks = [t["blocks"] for t in tones]
    run_row = {
        "run_id": run_id, "conditions": conditions,
        "tone_time": MESSAGE_TONE_TIME, "pause_time": PAUSE_TIME,
        "message": message, "received": received_text,
        "n_chars": n_chars, "n_symbols": n_symbols,
        "synced": int(bool(rx.get("synced"))), "timed_out": int(bool(rx.get("timed_out"))),
        "exact": int(received_text == message),
        "char_substitutions": c_sub, "char_deletions": c_del, "char_insertions": c_ins,
        "char_error_rate": round(cer, 4), "char_accuracy": round(max(0.0, 1 - cer), 4),
        "symbol_substitutions": s_sub, "symbol_deletions": s_del, "symbol_insertions": s_ins,
        "symbol_error_rate": round((s_sub + s_del + s_ins) / max(1, n_symbols), 4),
        "duration_s": round(duration, 3), "latency_s": round(latency, 3),
        "decode_wait_s": round(latency - duration, 3),
        "bits_per_symbol": round(bits_per_symbol, 3),
        "gross_bitrate_bps": round(bits_per_symbol / (MESSAGE_TONE_TIME + PAUSE_TIME), 3),
        "effective_bitrate_bps": round(n_symbols * bits_per_symbol / duration, 3),
        "payload_bitrate_bps": round(n_chars * bits_per_char / duration, 3),
        "goodput_bps": round(c_ok * bits_per_char / duration, 3),
        "goodput_chars_s": round(c_ok / duration, 3),
        "mean_abs_cents": round(statistics.mean(matched_cents), 1) if matched_cents else None,
        "max_abs_cents": max(matched_cents) if matched_cents else None,
        "mean_blocks_per_tone": round(statistics.mean(blocks), 2) if blocks else None,
        "min_blocks_per_tone": min(blocks) if blocks else None,
        "decode_error": rx.get("decode_error") if rx else "receiver crashed",
    }
    return run_row, symbol_rows


def open_csv(path, fields):
    is_new = not path.exists()
    f = path.open("a", newline="", encoding="utf-8")
    writer = csv.DictWriter(f, fields)
    if is_new:
        writer.writeheader()
    return f, writer


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", help="text file, one message per line")
    parser.add_argument("--repeats", type=int, default=1, help="how many times to send each line")
    parser.add_argument("--conditions", default="default",
                        help="free-text label of the setup, e.g. 'desk, 50 cm, quiet'")
    parser.add_argument("--out", default="results", help="output directory for the CSV files")
    parser.add_argument("--input-device", help="part of the input device's name, e.g. 'Scarlett'")
    parser.add_argument("--end-silence", type=float, default=3.0,
                        help="--human only: seconds of silence that end a message (default 3)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--listen-only", action="store_true",
                      help="two-laptop mode: only receive, broadcaster.py runs on the other laptop")
    mode.add_argument("--human", action="store_true",
                      help="a person plays the messages, e.g. on a piano; prints the notes to play")
    mode.add_argument("--loopback", action="store_true",
                      help="cable from output to input of one interface, one full-duplex stream")
    args = parser.parse_args()

    if args.input_device:
        sd.default.device = (args.input_device, sd.default.device[1])

    alphabet = ALPHABET_SIZE or detect_alphabet_size()
    bits_per_symbol = math.log2(alphabet)
    charset = CHARSET_SIZE or detect_charset_size()
    bits_per_char = math.log2(charset)  # information carried by one character of the message
    print(f"Tone time {MESSAGE_TONE_TIME} s, pause {PAUSE_TIME} s, "
          f"charset {charset} characters = {bits_per_char:.2f} bit/char, "
          f"alphabet {alphabet} tones = {bits_per_symbol:.2f} bit/symbol, "
          f"gross bit rate {bits_per_symbol / (MESSAGE_TONE_TIME + PAUSE_TIME):.2f} bit/s\n")

    text = Path(args.file).read_text(encoding="utf-8")
    messages = [line.strip() for line in text.splitlines() if line.strip()]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    runs_file, run_writer = open_csv(out / "runs.csv", RUN_FIELDS)
    symbols_file, symbol_writer = open_csv(out / "symbols.csv", SYMBOL_FIELDS)

    rows = []
    total = args.repeats * len(messages)
    session = time.strftime("%Y%m%d-%H%M%S")
    try:
        for n, message in enumerate(messages * args.repeats, 1):
            try:
                sent_midis = list(encode_to_midi(message))
            except Exception as e:
                print(f"[{n}/{total}] SKIP, codec can't encode it ({e!r}): {message!r}")
                continue

            if args.human:
                rx, duration, latency = listen_human(message, sent_midis, args.end_silence)
            elif args.listen_only:
                rx, duration, latency = listen_one(message, first=not rows)
            else:
                rx, duration, latency = run_one(message, args.loopback)
            run_row, symbol_rows = evaluate(f"{session}-{n}", args.conditions, message,
                                            sent_midis, rx, duration, latency,
                                            bits_per_symbol, bits_per_char)
            run_writer.writerow(run_row)
            symbol_writer.writerows(symbol_rows)
            runs_file.flush()
            symbols_file.flush()
            rows.append(run_row)

            if run_row["exact"]:
                status = "OK  "
            elif not run_row["synced"]:
                status = "SYNC"   # start tone not heard
            elif run_row["timed_out"]:
                status = "TIME"   # end-of-message silence never came
            else:
                status = "ERR "
            cents = run_row["mean_abs_cents"]
            print(f"[{n}/{total}] {status} CER {run_row['char_error_rate']:.1%}, "
                  f"goodput {run_row['goodput_bps']:.2f} bit/s, latency {run_row['latency_s']} s"
                  + (f", |cents| {cents}" if cents is not None else ""))
            if not run_row["exact"]:
                print(f"    sent:     {message!r}")
                print(f"    received: {run_row['received']!r}")
            if not (args.listen_only or args.human):
                time.sleep(PAUSE_BETWEEN_RUNS)
    finally:
        runs_file.close()
        symbols_file.close()

    if rows:
        def avg(key):
            values = [r[key] for r in rows if r[key] is not None and not math.isnan(r[key])]
            return statistics.mean(values) if values else float("nan")
        print(f"\nSummary for tone time {MESSAGE_TONE_TIME} s ({len(rows)} messages):")
        print(f"  synced:           {avg('synced'):.0%}")
        print(f"  timed out:        {avg('timed_out'):.0%}")
        print(f"  exact messages:   {avg('exact'):.0%}")
        print(f"  char error rate:  {avg('char_error_rate'):.2%}")
        print(f"  gross bit rate:   {rows[0]['gross_bitrate_bps']:.2f} bit/s")
        print(f"  effective rate:   {avg('effective_bitrate_bps'):.2f} bit/s")
        print(f"  goodput:          {avg('goodput_bps'):.2f} bit/s")
        print(f"  latency:          {avg('latency_s'):.2f} s")


if __name__ == "__main__":
    main()