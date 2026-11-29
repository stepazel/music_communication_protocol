"""Sends every line of a text file through broadcaster -> receiver and reports the results.

Usage: python run_tests.py sentences.txt [results.csv]

Results are appended to the CSV (default results.csv) together with MESSAGE_TONE_TIME,
so runs with different tone lengths can be compared later.
"""
import csv
import sys
import threading
import time
from difflib import SequenceMatcher
from pathlib import Path

from broadcaster import broadcast
from receiver import receive
from constants import MESSAGE_TONE_TIME

PAUSE_BETWEEN_RUNS = 1.0   # seconds; lets room echo die down before the next message


def run_one(message):
    """Starts the receiver in a background thread, broadcasts, returns (received, duration)."""
    result = {"received": None}
    ready = threading.Event()

    def listen():
        try:
            result["received"] = receive(ready=ready, verbose=False)
        except Exception as e:  # e.g. decode_from_midi failing on garbage
            print(f"    receiver error: {e!r}")
        finally:
            ready.set()  # never leave the main thread waiting

    listener = threading.Thread(target=listen)
    listener.start()
    ready.wait()             # broadcast only once the microphone is listening
    duration = broadcast(message)
    listener.join()
    return result["received"], duration


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    text = Path(sys.argv[1]).read_text(encoding="utf-8")
    messages = [line.strip() for line in text.splitlines() if line.strip()]
    csv_path = Path(sys.argv[2] if len(sys.argv) > 2 else "results.csv")
    write_header = not csv_path.exists()

    exact_count = 0
    accuracy_sum = 0.0
    with csv_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if write_header:
            writer.writerow(["tone_time", "sent", "received", "exact",
                             "accuracy", "duration_s", "chars_per_s"])

        for i, message in enumerate(messages, 1):
            if not message.isascii():
                print(f"[{i}/{len(messages)}] SKIP (not ASCII): {message!r}")
                continue

            received, duration = run_one(message)
            received = received or ""
            exact = received == message
            accuracy = SequenceMatcher(None, message, received).ratio()
            chars_per_s = len(message) / duration

            exact_count += exact
            accuracy_sum += accuracy
            status = "OK " if exact else "ERR"
            print(f"[{i}/{len(messages)}] {status} accuracy {accuracy:.0%}, "
                  f"{chars_per_s:.2f} chars/s, {duration:.1f} s")
            if not exact:
                print(f"    sent:     {message!r}")
                print(f"    received: {received!r}")

            writer.writerow([MESSAGE_TONE_TIME, message, received, exact,
                             f"{accuracy:.3f}", f"{duration:.2f}", f"{chars_per_s:.2f}"])
            time.sleep(PAUSE_BETWEEN_RUNS)

    n = len(messages)
    print(f"\nTone time {MESSAGE_TONE_TIME} s: {exact_count}/{n} exact, "
          f"mean accuracy {accuracy_sum / n:.1%}")


if __name__ == "__main__":
    main()
