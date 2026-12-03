# Music Communication Protocol

This protocol aims to send and receive data through music - notes.

## Protocol characteristics

- Simplex (one-way communication)
- Not reliable
- Broadcast, connectionless
- Modulation - 32 symbols (5 bits) = 32 tones on a MIDI (semitone) grid
- Frames = Start tone (4T); tone + pause (1 + 1 T); 1 s silence to mark the end
- One parameter T = tone time
- Not encrypted

## Basic flow

0. Receiver and sender agree upon the same protocol parameters
1. The sender broadcasts a message through its output device
2. The receiver actively listens to the starting tone and then begins writing down the notes
3. After the broadcast end (marked by 1s silence), the receiver can read the full machine (and do what it wants with it)

**Theoretical limits:**
- The shorter the tone, the higher the bracket TODO ??
- Sample rate - how ??
- anything other??

## Protocol parameters (TODO jak si vede ,ale anglicky?)

For the measuring process, I kept some parameters constant and tweaked the others.

**Constant throughout the whole process:** 
- sample rate (48 kHz)

**Tweaked:**
- individual tone time (from 1 s to 0.003 s)
- tone frequency spectrum (going up to 20 kHz)

**Measured:**
- goodput = throughput + loss
- latency
- losses (due to physical conditions and/or protocol limits)

## Results

### Physical layer
- Condenser mic is better than a dynamic mic
- More than 1m distance and we begin to see losses
- 5 meters is the end zone - not even high volume can broadcast the message

### Protocol
- At T=0.05s, we begin to see losses
  - It's because the lower tone frequencies are closer together, making them harder to distinguish
  - Need to move the frequency spectrum higher
- The protocol hit the limit at T = 0.000s
  - We can begin to see some losses (4%)
  - Under that, the losses become more prevalent

## Potential improvements
- Higher sample rate → possibility of higher frequency spectrum
- Higher frequency spectrum not utilized properly → smaller steps between tones (microtones instead of half-steps)
- Shorten or remove the waiting-for-silence
  - It artificially increases the latency by ~1s.
  - Could wait for certain end tone
- 