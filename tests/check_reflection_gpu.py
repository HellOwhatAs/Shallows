"""Optional GPU regressions. Run from the source root with wgpu installed.

Use the released WGSL functions unchanged. A flat, constant-depth bank
isolates SSR edge weighting from changing terrain and moving clouds.
"""
import re
import unittest
from array import array
from pathlib import Path

from wgpu.utils.compute import compute_with_buffers

SOURCE = (Path(__file__).resolve().parents[1] / "pack" / "surface.wgsl").read_text(encoding="utf-8")


def declaration(name):
    pattern = rf"^(?:struct|fn) {name}\b.*?^\}}"
    return re.search(pattern, SOURCE, re.MULTILINE | re.DOTALL)[0]


FIXTURE = """
struct TestFrame {
    projection: mat4x4f,
    projection_inverse: mat4x4f,
    view: mat4x4f,
    far: f32,
}
var<private> frame: TestFrame;
fn sl_pixel(uv: vec2f, size: vec2f) -> vec2i { return vec2i(uv * size); }
var<private> strip: vec4f;
var<private> taps: u32;
fn sl_depth(px: vec2i) -> f32 {
    taps += 1u;
    let covered = f32(px.y) >= strip.x && f32(px.y) < strip.x + strip.y;
    return select(strip.w, strip.z, covered);
}
fn sl_coast_color(uv: vec2f, size: vec2f, hit: f32, travel: f32, width: f32) -> vec3f {
    return vec3f(uv, hit);
}
@group(0) @binding(0) var<storage, read> cases: array<vec4f>;
@group(0) @binding(1) var<storage, read_write> results: array<vec4f>;
"""
SHADER = FIXTURE + "\n".join(declaration(name) for name in (
    "sl_limit_reflection_slope", "SlCoastEdge", "sl_coast_edge", "sl_coast"
)) + """
@compute @workgroup_size(1)
fn main(@builtin(global_invocation_id) id: vec3u) {
    let c = cases[id.x];
    strip = vec4f(0., 0., 0., 0.06);
    let h = c.z;
    let view = vec3f(sqrt(1.0 - h*h), -h, 0.0);
    let t = sl_limit_reflection_slope(view, vec2f(c.w, 0.0));
    let r = reflect(view, normalize(vec3f(t.x, 1.0, t.y)));

    frame.far = 1024.0;
    frame.projection = mat4x4f(1.,0.,0.,0., 0.,1.,0.,0., 0.,0.,0.,-1., 0.,0.,0.1,0.);
    frame.projection_inverse = mat4x4f(1.,0.,0.,0., 0.,1.,0.,0., 0.,0.,0.,10., 0.,0.,-1.,0.);
    frame.view = mat4x4f(1.,0.,0.,0., 0.,1.,0.,0., 0.,0.,1.,0., 0.,0.,0.,1.);
    // Negative c.z selects an occlusion test. The water starts at
    // depth .1, with a controlled strip and a constant bank behind it.
    if c.z < 0. {
        strip = vec4f(c.xy, -c.z, c.w);
        let start = vec4f(0., -0.12, 0.1, 1.);
        let ray = normalize(vec3f(0., 0.12, -1.));
        let hit = sl_coast(vec2f(.5, .56), vec2f(1920., 1080.), start, ray, 0.);
        results[id.x] = vec4f(f32(taps), hit.y * 1080., hit.z, hit.a);
        return;
    }
    let uv = vec2f(c.x, 0.56);
    let start = vec4f(2.0*c.x-1.0, -0.12, 0.1, 1.0);
    let ray = normalize(vec3f(start.x + 2.0*c.y/(1.0-1.0/frame.far), 0.12, -1.0));
    let hit = sl_coast(uv, vec2f(1920., 1080.), start, ray, 0.0);
    let edge = sl_coast_edge(c.x, c.y);
    results[id.x] = vec4f(edge.dx, edge.confidence_floor, hit.a, r.y);
}
"""


def run(rows):
    data = array("f", (value for row in rows for value in row))
    return compute_with_buffers({0: data}, {1: (len(rows), 4, "f")}, SHADER, n=len(rows))[1].tolist()


class WaterReflection(unittest.TestCase):
    def test_foreground_never_becomes_the_bank(self):
        rows = [(y, w, -.20, d / 400) for d in range(4, 40)
                for w in (3, 6, 8, 11, 15, 20) for y in range(475, 597)]
        hits = 0
        for (y, width, _, bank), (taps, py, depth, confidence) in zip(rows, run(rows)):
            self.assertLessEqual(taps, 9)
            if confidence > 0:
                self.assertAlmostEqual(depth, bank)
                self.assertFalse(y <= py < y + width)
            hits += confidence > .5
        self.assertGreater(hits / len(rows), .92)
        # An obscured sky or an entirely blocked ray has no visible candidate.
        for taps, _, _, weight in run([(594, 8, -.2, 0), (470, 140, -.2, .06), (0, 0, -.2, 0)]):
            self.assertEqual(weight, 0)
            self.assertLessEqual(taps, 9)

    def test_horizontal_reversal_and_mirror(self):
        for width in (960, 1920, 3840):
            for side in (1, -1):
                x = 1.5 / width
                x = x if side == 1 else 1.0 - x
                shifts = (-1e-5, -1e-6, 0, 1e-6, 1e-5)
                rows = [(x, side * s, .05, 0) for s in shifts]
                for s, (dx, floor, weight, _) in zip(shifts, run(rows)):
                    self.assertAlmostEqual(dx, side * max(0, s), places=7)
                    self.assertAlmostEqual(floor, 1.0)
                    self.assertAlmostEqual(weight, 1.0)

    def test_long_traces_and_interior(self):
        for x, delta in ((.5, .01), (.001, .15), (.999, -.15), (.1, -.08)):
            dx, floor, _, _ = run([(x, delta, .05, 0)])[0]
            self.assertAlmostEqual(dx, delta)
            self.assertEqual(floor, 0)
        # An outward trace reaching the edge from well inside must still fade.
        for x, delta in ((.09, -.09), (.91, .09)):
            dx, floor, _, _ = run([(x, delta, .05, 0)])[0]
            self.assertLess(floor, .001)
            self.assertAlmostEqual(abs(dx), .08992, places=5)

    def test_reflection_above_horizon(self):
        rows = [(.5, 0, h, t) for h in (1e-5, .002, .08, .6, 1.)
                for t in (-.2, 0., .1, .7, 1.)]
        for (_, _, h, t), (_, _, _, ry) in zip(rows, run(rows)):
            self.assertGreater(ry, 0)
            if t == 0:
                self.assertAlmostEqual(ry, h, places=6)


if __name__ == "__main__":
    unittest.main()
