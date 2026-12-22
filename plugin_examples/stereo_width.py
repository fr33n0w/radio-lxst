"""Stereo width: mid/side balance."""
import numpy as np

NAME = "Stereo width"
KIND = "dsp"
ABOUT = "Wider or narrower stereo. 100% leaves it as it is, 0% is mono."
PARAMS = {"width": (0.0, 200.0, 130.0, "%")}


def process(block, rate, p):
    mid = (block[:, 0] + block[:, 1]) * 0.5
    side = (block[:, 0] - block[:, 1]) * 0.5 * (p["width"] / 100)
    return np.stack((mid + side, mid - side), axis=1)
