"""Bake two periodic rain fields' shared phase atlas.

RG stores the local peak slope. B is the crest arrival relative to a
tile's midpoint and A is a rank-biased second moment. A shader can reconstruct
a narrow moving front with one bilinear lookup per layer.
"""
import numpy as np

CORE, GRID, PERIOD = 160, 8, 2.5
COUNT = GRID * GRID
SIDE = 4.0  # generator units. WGSL maps this tile to 3.2 and ~3.7 blocks.


def smooth(x):
    u = np.clip(x, 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


BASE = 42


def drops():
    """Reserve the original drops, then place the extras in quieter gaps."""
    base = np.random.default_rng(30422026).random((BASE, 6))
    base[:, 3:] = (0.39, 0.57, 0.60) + base[:, 3:] * (0.15, 0.14, 0.4)
    result = np.empty((2 * BASE, 6))
    result[:BASE] = base
    gen = np.random.default_rng(112)
    # A ranked drop only has to fit once. Rain and thunder can then select
    # a nested subset without moving a single impact or restarting the clock.
    # Draw sizes independently of the placement search so the extra
    # population is not biased toward shorter, easier-to-fit waves.
    props = np.random.default_rng(943).random((BASE, 3))
    props = (0.39, 0.57, 0.60) + props * (0.15, 0.14, 0.4)
    props[:, 0] *= 1.0 + 0.16 * smooth((np.arange(BASE) - 20) / 10)
    # Place wide rings first, then restore the independent activation order.
    order = np.argsort(-props[:, 0] * props[:, 1])
    for k, (life, speed, strength) in enumerate(props[order]):
        older = result[:BASE + k]
        for _ in range(4500):
            x, y, birth = gen.random(3)
            # Compare simultaneous wave radii on the periodic space-time tile.
            # The extra time pad allows six reserved slices and one for interpolation.
            delta = (older[:, :2] - (x, y) + 0.5) % 1.0 - 0.5
            distance = SIDE * np.hypot(delta[:, 0], delta[:, 1])
            dt = PERIOD * ((older[:, 2] - birth + 0.5) % 1.0 - 0.5)
            pad = PERIOD * 7 / COUNT
            a, b = 0.87 * older[:, 3], 0.87 * life
            ta = np.minimum(a, b + pad - dt)
            tb = np.minimum(b, a + pad + dt)
            reach = ta * older[:, 4] + tb * speed + 0.116
            if not np.any((ta > 0) & (tb > 0) & (distance < reach)):
                result[BASE + k] = x, y, birth, life, speed, strength
                break
        else:
            raise RuntimeError("No space for the next rain impact")
    result[BASE + order] = result[BASE:].copy()
    return result


def activation_rank(n):
    return 0 if n < BASE else 14 + round(54 * (n - BASE + 0.5) / BASE)


def impacts():
    y, x = (np.indices((CORE, CORE)) + 0.5) / CORE
    for n, (cx, cy, birth, lifetime, speed, gain) in enumerate(drops()):
        dx = ((x - cx + 0.5) % 1.0 - 0.5) * SIDE
        dy = ((y - cy + 0.5) % 1.0 - 0.5) * SIDE
        r = np.hypot(dx, dy)
        # The initial impulse propagates a little faster than the outer ring.
        # Invert radius(t) with a monotone lookup, once at bake time.
        t = np.linspace(0.0, lifetime, 512)
        radius = 0.017 + speed * t + 0.021 * (1.0 - np.exp(-t / 0.060))
        j, i = np.where(r < radius[-1])
        age = np.interp(r[j, i], radius, t)
        angle = np.arctan2(dy[j, i], dx[j, i])
        # A slight asymmetry prevents a perfectly uniform bright outline.
        variation = (0.95 + 0.22 * np.cos(2.0 * angle + 2.0 * np.pi * birth)
                     + 0.15 * np.sin(3.0 * angle + 2.0 * np.pi * cx))
        envelope = smooth(age / 0.040) * (1.0 - smooth((age / lifetime - 0.08) / 0.92))
        peak = 0.75 * gain * envelope * variation
        slope = peak[:, None] * np.stack((np.cos(angle), np.sin(angle)), axis=-1)
        # Keep the phase at the centre while the wave rises. The slope
        # remains zero at birth, but an empty texel would corrupt the rank
        # of a neighbour through linear filtering.
        peak[age < 0.04] = np.maximum(peak[age < 0.04], 0.15)
        arrival = (birth + age / PERIOD) * COUNT
        # The first 42 drops use the original phase-variance rejection.
        # Rank is constant across the entire expanding wave, including wrap.
        bias = activation_rank(n)
        yield j, i, arrival, peak, slope, np.full_like(j, bias)


def crest_atlas():
    atlas = np.empty((COUNT, CORE, CORE, 4), dtype=np.uint8)
    atlas[:] = [128, 128, 128, 255]
    # Each passage owns a guard interval around its crest. Reserve the full
    # interval at once in strength order, so a different event cannot replace
    # it halfway through. Other-layer crests still add independently in WGSL.
    j, i, arrival, peak, slope, bias = (np.concatenate(a) for a in zip(*impacts()))
    rg = np.clip(np.rint(slope * 134.0) + 128, 0, 255).astype(np.uint8)
    # Store even 1/32-slice ticks. Then shifting any arrival by one slice
    # changes its encoded second moment by an integer, including at 63 -> 0.
    # Half-up rounding keeps that property at ties as well.
    tick = 2 * np.rint(arrival * 16).astype(np.int32)
    tiles = (tick[:, None] + 16) // 32 + np.arange(-4, 4)
    offset = tick[:, None] - (tiles * 32 + 16)
    phase = np.clip(offset + 128, 0, 255).astype(np.uint8)
    moment = np.clip(128 - bias[:, None] + np.floor(offset**2 / 128.0 + 0.5), 0, 255).astype(np.uint8)
    tiles %= COUNT
    # Give the original drops preference in near-ties.
    rank = np.argsort((bias > 0) * 0.05 - peak, kind="stable")
    busy = np.zeros((COUNT, CORE, CORE), dtype=bool)
    chosen = []
    for n in rank:
        if peak[n] < 0.021:
            continue
        key = tiles[n, 1:-1], j[n], i[n]
        if not busy[key].any():
            busy[key] = True
            chosen.append(n)
    # Extend high-contrast crests on either side. Extras also need guards
    # for the density gate. Avoid spending PNG space on imperceptible tails.
    for n in chosen:
        free = ~busy[tiles[n], j[n], i[n]]
        free[[0, -1]] &= peak[n] > (0.09 if bias[n] else 0.39)
        free[1:-1] = True
        key = tiles[n, free], j[n], i[n]
        busy[key] = True
        atlas[key + (slice(0, 2),)] = rg[n]
        atlas[key + (2,)] = phase[n, free]
        atlas[key + (3,)] = moment[n, free]
    # One texel of wrap padding on every side of each tile.
    padded = np.pad(atlas, ((0, 0), (1, 1), (1, 1), (0, 0)), mode="wrap")
    width = CORE + 2
    return padded.reshape(GRID, GRID, width, width, 4).transpose(0, 2, 1, 3, 4).reshape(
        GRID * width, GRID * width, 4
    )


def contact_rows():
    """Index the first dip and rebound without disturbing any travelling crest.

    An 18 x 18 cell grid fits four time slices per atlas row. Store centres
    relative to cell midpoints and birth relative to slice start, all in
    units of 1/128 cell. Quantize once before duplicating across boundaries.
    The second plane is read only where two nearby events share a cell.
    """
    size, steps = 18, 16
    radius, duration = 0.45, 0.875  # cell units, shared with sl_impact
    records = np.zeros((2, steps, size, size, 4), dtype=np.uint8)
    for n, (x, y, start, _, _, gain) in enumerate(drops()):
        centre = np.rint(np.array([x * size, y * size, start * steps]) * 128).astype(int)
        cx, cy, birth = centre / 128.
        # The first 42 drops always run. Codes 6..10 carry their amplitude.
        # Codes 15..67 are the existing rain/thunder activation ranks.
        code = activation_rank(n) or round(10 * gain)
        for t in range(int(birth), int(birth + duration) + 1):
            for v in range(int(np.floor(cy - radius)), int(cy + radius) + 1):
                for u in range(int(np.floor(cx - radius)), int(cx + radius) + 1):
                    dx = max(abs(cx - u - 0.5) - 0.5, 0.)
                    dy = max(abs(cy - v - 0.5) - 0.5, 0.)
                    if dx * dx + dy * dy >= radius * radius:
                        continue
                    local = centre - 128 * np.array([u, v, t]) + [64, 64, 128]
                    if min(local) < 0 or max(local) > 255:
                        raise ValueError("impact record overflow")
                    slots = records[:, t % steps, v % size, u % size]
                    second = int(slots[0, 3] != 0)
                    if slots[second, 3] != 0:
                        raise ValueError("more than two contacts in one cell")
                    slots[second, :3] = local
                    slots[second, 3] = code
                    if second:
                        slots[0, 3] |= 128
    return records.reshape(-1, GRID * (CORE + 2), 4)


def rain_atlas():
    return np.concatenate([crest_atlas(), contact_rows()], axis=0)
