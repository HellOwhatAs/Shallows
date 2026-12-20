"""Rebuild or check the four periodic RGBA8 lookup tables used by Shallows.

The generation path uses only seeded mathematical fields. PNG alpha stores
data, so the images must be loaded without premultiplication or compositing.
"""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, map_coordinates, percentile_filter
from scipy.spatial import cKDTree


N = 512
Y, X = np.indices((N, N))


def rng(seed):
    return np.random.Generator(np.random.PCG64(seed))


def normalize(a):
    return (a - a.mean()) / a.std()


def warp(a, dy, dx):
    return map_coordinates(a, [Y + dy, X + dx], mode="grid-wrap", order=3)


def quantize(a):
    return np.uint8(np.clip(a, 0, 1) * 255 + 0.5)


def water_slopes():
    """Generate two spatial derivatives of a warped periodic height field."""
    rand = rng(10241)
    axis = np.fft.fftfreq(N) * N
    ky, kx = np.meshgrid(axis, axis, indexing="ij")
    k = np.maximum(1e-5, np.hypot(ky, kx))

    def noise(spectrum):
        freq = np.fft.fft2(rand.standard_normal((N, N)))
        return normalize(np.fft.ifft2(freq * spectrum).real)

    def band(cut, falloff, end):
        return noise((1 - np.exp(-(k / cut)**4)) * k**(-1 - falloff) * np.exp(-(k / end)**2))

    along = kx * 0.90 + ky * 0.436
    across = ky * 0.90 - kx * 0.436
    radius = np.hypot(along, 1.55 * across)
    height = noise((1 - np.exp(-(radius / 9)**4)) * (1 + radius)**-1.96
                   * np.exp(-(radius / 78)**2) * (0.34 + 0.66 * (along / k)**2))
    height += 0.36 * band(16, 0.84, 65)
    height = warp(height, 1.4 * band(5, 0.7, 19), 1.7 * band(5, 0.65, 19))
    freq = np.fft.fft2(height)
    dx, dy = [np.fft.ifft2(freq * 1j * d).real for d in (kx, ky)]
    scale = np.sqrt(0.5 * (dx.var() + dy.var()))
    slopes = np.stack([dx, dy], axis=-1)
    return np.uint8(np.rint(np.clip((0.5 + 0.15 * slopes / scale) * 255, 0, 255)))


def filtered_slopes(rg):
    """Pack two low-pass levels, with double amplitude in the second pair."""
    slopes = rg.astype(float) / 255 - 0.5

    def level(sigma, gain):
        filtered = gaussian_filter(slopes, (sigma, sigma, 0), mode="wrap")
        half = filtered.reshape(N // 2, 2, N // 2, 2, 2).mean((1, 3))
        return np.uint8(np.rint(255 * (0.5 + half * gain)))

    return np.concatenate([level(3.1, 1), level(8.2, 2)], axis=-1)


def smooth_noise(rand, sigma):
    a = gaussian_filter(rand.normal(size=(N, N)), sigma, mode="wrap")
    return a / a.std()


def cloud_banks():
    """Build cloud relief and coarse density from overlapping spherical caps."""
    rand = rng(228)
    distance = np.full((N, N), -100.0)
    height = np.zeros_like(distance)

    def puff(x, y, radius, z):
        extent = int(radius + 34)
        xs = np.arange(int(x) - extent, int(x) + extent + 1)
        ys = np.arange(int(y) - extent, int(y) + extent + 1)
        squared = (xs - x)[None, :]**2 + (ys - y)[:, None]**2
        index = (ys[:, None] % N, xs[None, :] % N)
        inside = radius - np.sqrt(squared)
        distance[index] = np.maximum(distance[index], inside)
        cap = np.sqrt(np.maximum(radius**2 - squared, 0.0))
        height[index] = np.maximum(height[index], (cap + z) * np.clip(1 + inside * 0.4, 0, 1))

    for _ in range(17):
        ox, oy = rand.random(2) * N
        angle = rand.random() * 6.28
        scale = rand.uniform(0.62, 1.32)
        for j in range(rand.integers(2, 6)):
            r = scale * rand.uniform(15, 27)
            offset = (j - 1.75) * 20 * scale
            x = ox + offset * np.cos(angle) + rand.normal() * 6
            y = oy + offset * np.sin(angle) + rand.normal() * 6
            puff(x, y, r, r * rand.uniform(0.1, 0.55))
            for a in np.arange(0, 6.28, 0.89):
                rise = rand.uniform(0.1, 0.5)
                rr = rand.uniform(0.48, 0.79) * r
                x1 = x + np.cos(a) * r * 0.96
                y1 = y + np.sin(a) * r * 0.96
                puff(x1, y1, rr, rr * rise + 0.15 * r)
                for b in (a - 0.67, a + 0.67):
                    puff(x1 + np.cos(b) * rr * 0.90, y1 + np.sin(b) * rr * 0.90,
                         rr * rand.uniform(0.39, 0.62), rr * 0.25)

    def noise(sigma):
        return smooth_noise(rand, sigma)

    def bias():
        return 1.1 * noise(3) + 0.55 * noise(1.25) + 0.15 * noise(0.6) + 2.0 * noise(10)

    dy, dx = bias(), bias()
    edge = warp(distance, dy, dx)
    cap = warp(gaussian_filter(height, 0.65, mode="wrap"), dy, dx)
    detail = (0.122 * noise(28) + 0.099 * noise(13) + 0.071 * noise(6)
              + 0.048 * noise(3.0) + 0.025 * noise(1.55) + 0.012 * noise(0.74))
    density = 0.511 + edge * 0.013 + 0.14 * detail + 0.00207 * cap
    relief = 0.385 + cap * 0.0128 + detail * 0.91
    return quantize(relief), quantize(density)


def cloud_density(relief, density):
    """Vary optical depth inside cloud silhouettes at four scales."""
    rand = rng(491)

    def noise(sigma):
        return smooth_noise(rand, sigma)

    def bias():
        return 1.05 * noise(3.3) + 0.51 * noise(1.52) + 0.20 * noise(0.64) + 2.4 * noise(10)

    def billow(scale):
        sites = rand.uniform(0, N, (int((N / scale)**2), 2))
        tree = cKDTree(sites, boxsize=N)
        distances = tree.query(np.stack([Y, X], axis=-1), k=2)[0]
        first, second = distances[..., 0], distances[..., 1]
        return normalize(np.exp(-1.44 * (first / scale)**2) + 0.11 * ((second - first) / scale))

    dy, dx = bias(), bias()
    body = 0.29 * billow(20) + 0.17 * billow(11) + 0.105 * billow(6) + 0.072 * billow(3.1)
    detail = warp(body, dy, dx) + 0.24 * noise(15) + 0.085 * noise(4.3) + 0.035 * noise(1.5)
    alpha = 0.54 + (density / 255 - 0.56) * 0.79 + 0.065 * (relief / 255 - 0.54) + 0.172 * detail
    return np.uint8(np.clip(np.rint(alpha * 255), 0, 255))


def cloud_extent(relief, alpha):
    """Pack cloud mass, neighborhood coverage, and independent shading variation."""
    def coarse(a):
        return a.reshape(N // 4, 4, N // 4, 4).mean((1, 3))

    density, height = alpha / 255, relief / 255
    mass = coarse(0.66 * density + 0.34 * height)
    shape = gaussian_filter(coarse(density + 0.19 * (height - 0.54)), 0.9, mode="wrap")
    layers = []
    for radius in (5, 10, 15):
        y, x = np.mgrid[-radius:radius+1, -radius:radius+1]
        disc = x*x + y*y <= radius*radius
        lower = percentile_filter(shape, 14, footprint=disc, mode="wrap")
        layers.append(gaussian_filter(lower, 1.15, mode="wrap"))
    # Preserve the 8-bit intermediate rounding before combining scales.
    span = (quantize(np.stack(layers, axis=2)) / 255) @ np.array([0.10, 0.28, 0.62])
    field = gaussian_filter(rng(42).normal(size=span.shape), sigma=12.0, mode="wrap")
    variation = 0.45 + 0.205 * normalize(field)
    return quantize(np.stack([mass, span, variation, np.ones_like(mass)], axis=2))


def textures():
    rg = water_slopes()
    relief, coarse_density = cloud_banks()
    alpha = cloud_density(relief, coarse_density)
    yield "field.png", np.dstack([rg, relief, alpha]), 9
    yield "wave_mip.png", filtered_slopes(rg), 9
    yield "extent.png", cloud_extent(relief, alpha), 6
    from rain_atlas import rain_atlas
    yield "rain.png", rain_atlas(), 9


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", type=Path, metavar="DIR", help="compare against existing RGBA files")
    mode.add_argument("--output", type=Path, metavar="DIR", help="write the four PNG files into DIR")
    args = parser.parse_args()
    if args.output is not None:
        args.output.mkdir(parents=True, exist_ok=True)
    for name, pixels, compression in textures():
        if args.check is not None:
            path = args.check / name
            with Image.open(path) as image:
                if image.mode != "RGBA" or not np.array_equal(pixels, np.asarray(image)):
                    raise SystemExit(f"{path} differs from the generated RGBA data")
            print(f"verified {path}")
        else:
            path = args.output / name
            Image.fromarray(pixels).save(path, compress_level=compression)
            print(f"wrote {path}")


if __name__ == "__main__":
    main()
