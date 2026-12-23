#!/usr/bin/env python3
"""Compose Valcon's startup sound: a breath of wind, a warm chord that opens like a sunrise and
three rising notes, the last one answered by a radar echo. Everything is calculated here, so
there is no recording and no licence but our own.

usage: sound.py OUTPUT.wav
"""
import array
import math
import random
import sys
import wave

RATE = 48000
LENGTH = 3.6
N = int(RATE * LENGTH)
TAU = 2 * math.pi


def note(track, start, pitch, level, attack, decay, harmonics):
    """Add a tone that swells for attack seconds and then dies away."""
    first = int(start * RATE)
    for n, strength in enumerate(harmonics, 1):
        step = TAU * pitch * n / RATE
        fall = math.exp(-(1 + .5 * (n - 1)) / (decay * RATE))       # higher harmonics fade sooner
        rise, amount = attack * RATE, level * strength
        for i in range(N - first):
            if i < rise:
                loud = amount * (.5 - .5 * math.cos(math.pi * i / rise))
            else:
                loud = amount = amount * fall
            track[first + i] += loud * math.sin(step * i)


def wind(track, peak, level, seed):
    """Soft filtered noise that comes and goes around peak seconds."""
    noise, low, lower = random.Random(seed), 0.0, 0.0
    for i in range(int(2.4 * RATE)):
        t = i / RATE
        loud = math.exp(-((t - peak) / .38) ** 2)
        low += (.02 + .05 * loud) * (noise.uniform(-1, 1) - low)
        lower += .012 * (low - lower)
        track[i] += level * loud * (low - lower)


def room(track, delays):
    """A little space around the sound: four feedback delays."""
    out = list(track)
    for delay in delays:
        line, k, soft = [0.0] * delay, 0, 0.0
        for i, dry in enumerate(track):
            wet = line[k]
            soft += .35 * (wet - soft)
            line[k] = dry + .72 * soft
            k = (k + 1) % delay
            out[i] += .16 * wet
    return out


def main():
    left, right = [0.0] * N, [0.0] * N
    wind(left, .55, .55, 1)
    wind(right, .75, .55, 2)
    # D, A, D, F sharp, A and E: open and bright, slightly wider on each side.
    for i, (pitch, level) in enumerate(((73.42, .10), (110.0, .07), (146.83, .075), (185.0, .045), (220.0, .045), (329.63, .022))):
        for track, detune in ((left, .9985), (right, 1.0015)):
            note(track, .05 + .07 * i, pitch * detune, level, .75, 1.0, (1, .34, .14, .06))
    bell = (1, .10, .16, .03)
    for start, pitch, level, place in ((.55, 440.0, .055, .38), (.85, 587.33, .055, .62), (1.2, 880.0, .06, .5),
                                       (1.52, 880.0, .024, .2), (1.84, 880.0, .012, .8), (2.16, 880.0, .006, .3)):
        note(left, start, pitch, level * (1 - place) * 1.6, .012, .42, bell)
        note(right, start, pitch, level * place * 1.6, .012, .42, bell)
    left, right = room(left, (1687, 2011, 2503, 3109)), room(right, (1777, 2089, 2417, 3221))
    top = max(max(map(abs, left)), max(map(abs, right)))
    samples = array.array("h")
    for i in range(N):
        end = min(1, (N - i) / (.7 * RATE))
        for track in (left, right):
            samples.append(round(track[i] / top * .38 * end * end * 32767))
    with wave.open(sys.argv[1], "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(samples.tobytes())


main()
