from math import hypot
from pathlib import Path
from statistics import mean

import numpy as np
from PIL import Image

SQUARE = 12
RADIUS = 80
GLASS_TOP = 83


def pixels(name):
    with Image.open(Path(__file__).with_name(name + ".png")) as image:
        return np.asarray(image.convert("RGB"), dtype=float).mean(axis=2)


def corner_contrast(corner, depth):
    jumps = []
    for x in range(SQUARE, RADIUS, SQUARE):
        for y in range(RADIUS):
            inset = RADIUS - hypot(RADIUS - (x - 0.5), RADIUS - y)
            if abs(inset - depth) <= 1:
                for view in (corner, corner.T):
                    jumps.append(abs(view[y, x] - view[y, x - 1]))
    return mean(jumps)


def side_contrast(side, x):
    middle = len(side) // 2
    strip = side[middle - 50 : middle + 50]
    return np.abs(strip[:, x] - strip[:, x - 1]).mean()


def main():
    glass = pixels("full")[GLASS_TOP:]
    sides = [glass, glass[:, ::-1], glass.T, glass.T[:, ::-1]]
    corners = [
        pixels("top-left"),
        pixels("top-right")[:, ::-1],
        pixels("bottom-left")[::-1],
        pixels("bottom-right")[::-1, ::-1],
    ]
    print("Depth | Left | Right | Top | Bottom | TL | TR | BL | BR")
    for x in range(SQUARE, 5 * SQUARE, SQUARE):
        depth = x - 0.5
        values = [side_contrast(side, x) for side in sides]
        values.extend(corner_contrast(corner, depth) for corner in corners)
        print(" | ".join(f"{value:.1f}" for value in [depth, *values]))


if __name__ == "__main__":
    main()
