"""Saturator: warm soft clipping, mixed with the dry sound."""
import numpy as np

NAME = "Saturator"
KIND = "dsp"
ABOUT = "Soft clipping (tanh) for warmth and loudness. Drive pushes into it, Mix blends it with the dry sound."
PARAMS = {
    "drive": (0.0, 24.0, 6.0, "dB"),
    "mix": (0.0, 100.0, 50.0, "%"),
    "output": (-12.0, 6.0, 0.0, "dB"),
}


def process(block, rate, p):
    g = 10 ** (p["drive"] / 20)
    wet = np.tanh(block * g) / np.tanh(g)
    m = p["mix"] / 100
    return (block * (1 - m) + wet * m) * 10 ** (p["output"] / 20)
