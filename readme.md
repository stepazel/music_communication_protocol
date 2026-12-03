# Music Communication Protocol

- This protocol aims to send and receive data through music - notes.
- The primary goal of this project was to communicate with a machine through music (which is fun)
- The secondary goal of this project was to find the physical boundaries of this simple protocol and its modulation.
  - It managed to achieve a throughput of **790 bit/s** - more than 2x the throughput of Bell 103 (300 bit/s)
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
- Two frequencies can be distinguished only if they differ by roughly $\frac{1}{T}$
  - So the shorter the tone, the less reliable are the lower frequencies
  - That's why we need to move the MIDI encoding higher with lower T
- Sample rate sets the highest frequency that can be used, according to Nyquist
  - i.e. 48 kHz sample rate → 24 kHz the highest tone
- Maximum theoretical bitrate is $\frac{5 bit}{2T}$
  - Because we have 32 character set and the pause is the same length as the tone

## Measurement setup

For the measuring process, I kept some parameters constant and tweaked the others.

**Constant throughout the whole process:** 
- sample rate (48 kHz)
- alphabet of 32 characters (5 bits per character)
- pause after tone T; start tone and its length 4T; end of message = silence 1 s
- three test sentences (in sentences.txt)

**Tweaked:**
- individual tone time (from 1 s to 0.003 s)
- tone frequency spectrum (going up to 20 kHz)
- physical conditions at constant T = 0.1 s

**Measured:**
- goodput = throughput - losses
- theoretical and effective bit rate 
- latency
- losses (due to physical conditions and/or protocol limits)

## Results

### Physical layer (T = 0.1 s, theoretical bit rate 25 bit/s)
 
![Losses by physical conditions](plots/1_losses_by_conditions.png)
 
*Share of characters lost under each physical condition, split by the type of error.*
 
| Conditions | Characters lost | Messages exact | Goodput |
|---|---|---|---|
| 2 laptops, SM57 40 cm | 0 % | 100 % | 23.9 bit/s |
| 2 laptops, external mic directly at the speaker | 0 % | 100 % | 23.9 bit/s |
| 2 laptops, SM57 close, moderately loud music | 0 % | 100 % | 23.9 bit/s |
| Table, 50 cm, quiet | 0.4 % | 78 % | 23.8 bit/s |
| 2 laptops, SM57 1.5 m | 4.8 % | 0 % | 22.7 bit/s |
| 2 laptops, 3 m | 32 % | 0 % | 16.0 bit/s |
| 2 laptops, SM57 close, loud music | 75 % | 11 % | 7.2 bit/s |
| 1 laptop, built-in mic, loud speaker 5 m | 92 % | 0 % | 2.3 bit/s |
| 1 laptop, built-in mic, very loud speaker 5 m | 98 % | 0 % | 0.6 bit/s |
 
- Condenser mic is better than a dynamic mic
- More than 1m distance and we begin to see losses
- 5 meters is the end zone - not even high volume can broadcast the message
- Over the air, losses are almost exclusively timing errors (deletions), not pitch errors
  - Wrong pitches and lost synchronization only appear with loud music
- Shortening the tone hurts much more over the air than in a cable
  - A one-laptop setup at T = 0.05 s lost 57–81 % of characters (two attempts), while the same T over a cable was error-free

### Protocol (loopback cable)
 
![Goodput vs tone time](plots/2_goodput_vs_tone_time.png)
 
*Goodput over a loopback cable for different tone times and codec offsets, compared with the theoretical bit rate.*
 
| Tone time T | Codec offset | Theoretical bit rate | Goodput | Accuracy | Latency |
|---|---|---|---|---|---|
| 0.05 s | 0 | 50 bit/s | 47.8 bit/s | 100 % | 7.8 s |
| 0.03 s | 0 | 83 bit/s | 70.1 bit/s | 87.9 % | 5.2 s |
| 0.03 s | +20 semitones | 83 bit/s | 79.7 bit/s | 100 % | 5.2 s |
| 0.003 s | +50 semitones | 833 bit/s | 790 bit/s | 99.1 % | 1.7 s |
 
- At T=0.03s, we begin to see losses
  - It's because the lower tone frequencies are closer together, making them harder to distinguish
  - Need to **move the frequency spectrum higher**
- The protocol hit the limit at T = 0.002s - 0.003s
  - Higher codec does not help as we reach the ~20 kHz ceiling
  - We can begin to see some losses (4%)
  - Under that, the losses become more prevalent
- **Without the room and physical limitations, goodput follows the theoretical 1/T curve**
  - the protocol is limited by the tone time

![Latency breakdown](plots/3_latency_breakdown.png)
 
*What the latency of one message consists of: the start tone, the data tones, and waiting for the end-of-message silence.*
 
- **The ~1.3 s wait for the end-of-message silence is fixed**, so with short tones it dominates: at T = 0.003 s it is 77 % of the whole latency, while the data itself takes only 0.4 s.
- 
![Protocol efficiency](plots/4_efficiency.png)
 
*Share of the theoretical bit rate that arrives as correct data, the rest split into losses and protocol overhead.*
 
- **The start tone costs a constant ~4 % of the bit rate**, because it scales with T.
  - Everything else between the theoretical bit rate and the goodput is caused by errors.

## Potential improvements
 
- **Higher sample rate → possibility of higher frequency spectrum**
- **Higher frequency spectrum not utilized properly** → smaller steps between tones (microtones instead of half-steps)
- **Shorten or remove the waiting-for-silence**
  - It artificially increases the latency by ~1s.
  - Could wait for certain end tone
- **Analyse whole tones instead of short blocks.** The start tone already gives exact timing, so the receiver could analyse each full tone as one window – four times better frequency resolution than the current T/4 blocks.
- **Detect only the known frequencies.** Measuring the energy at the 32 codec frequencies (Goertzel algorithm) and picking the strongest is more robust and far cheaper than searching for a spectral peak.
- **Remove the pauses between tones.** With exact timing from the start tone they are not needed, which would double the bit rate.
- **Cope with room echo.** For longer distances, a longer pause relative to the tone would keep the echo from merging neighbouring tones.



## Setup
![Setup](photo_documentation/setup.jpeg)

### Videos
[Perfect comunication](photo_documentation/mic_close.MOV)

[Communication with noise](photo_documentation/mic_including_noise.MOV)

[Me playing the protocol](photo_documentation/human480.mov)
