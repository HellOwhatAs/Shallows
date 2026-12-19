"""Optional WebGPU checks for the raster/depth convention in Horizon 11cd443."""
import unittest
from array import array
from pathlib import Path

from wgpu.utils.compute import compute_with_buffers

PACK = Path(__file__).resolve().parents[1] / "pack"
DIVE = (PACK / "underwater.wgsl").read_text(encoding="utf-8")
WATER = (PACK / "water.wgsl").read_text(encoding="utf-8")
PROJECTION = "\n".join((
    WATER[WATER.index("fn sl_pixel("):WATER.index("fn sl_room(")],
    DIVE[:DIVE.index("fn sl_bed_return(")],
    DIVE[DIVE.index("fn sl_window_uv("):DIVE.index("fn sl_exit_fog(")],
))
SHADER = """
struct Frame {
    projection: mat4x4f, projection_inverse: mat4x4f,
    view: mat4x4f, view_inverse: mat4x4f, jitter: vec2f,
}
var<private> frame: Frame;
const water_bend = 1.0;
@group(0) @binding(0) var<storage, read> cases: array<vec4f>;
@group(0) @binding(1) var<storage, read_write> results: array<vec4f>;
""" + PROJECTION + """
@compute @workgroup_size(1)
fn main(@builtin(global_invocation_id) id: vec3u) {
    let c = cases[id.x];
    let size = c.zw;
    frame.jitter = c.xy * 2.0 / size;
    frame.projection = mat4x4f(1.,0.,0.,0., 0.,2.,0.,0., 0.,0.,0.,-1., 0.,0.,0.125,0.);
    frame.projection_inverse = mat4x4f(1.,0.,0.,0., 0.,0.5,0.,0., 0.,0.,0.,8., 0.,0.,-1.,0.);
    // Roll the camera so both jitter axes contribute to reconstructed height.
    frame.view_inverse = mat4x4f(0.8,0.6,0.,0., -0.6,0.8,0.,0., 0.,0.,1.,0., 0.,0.,0.,1.);
    frame.view = transpose(frame.view_inverse);
    let clip = vec4f(2.,-1.,0.125,8.);
    let uv = sl_uv(clip);
    let px = sl_pixel(uv, size);
    let height = sl_height(sl_center(px, size), clip.z / clip.w);
    // A ray with no bend must keep the original fragment position.
    let screen = vec2f(.625,.5625) + vec2f(c.x,-c.y) / size;
    let dir = normalize((frame.view_inverse * vec4f(2.,-0.5,-8.,0.)).xyz);
    let dest = sl_window_uv(screen, dir, dir, vec3f(0.), 0.5, 1.);
    results[id.x] = vec4f(uv * size, height, length((dest - screen) * size));
}
"""


def halton(i, base):
    offset, scale = 0., 1.
    while i:
        i, digit = divmod(i, base)
        scale /= base
        offset += scale * digit
    return offset


class UnderwaterProjection(unittest.TestCase):
    def test_static_and_temporal_projection(self):
        # world_post.rs uses 8 * upscale² phases at the internal render size.
        cases = []
        for w, h, upscale in ((1920, 1080, 1), (853, 479, 2)):
            cases.append((0., 0., w, h))
            cases.extend((halton(i, 2) - .5, halton(i, 3) - .5, w, h)
                         for i in range(1, 8 * upscale**2 + 1))
        data = array("f", (v for case in cases for v in case))
        out = compute_with_buffers({0: data}, {1: (len(cases), 4, "f")}, SHADER, n=len(cases))
        for (dx, dy, w, h), (x, y, height, drift) in zip(cases, out[1].tolist()):
            u, v = .625 * w + dx, .5625 * h - dy
            self.assertAlmostEqual(x, u, delta=.0003)
            self.assertAlmostEqual(y, v, delta=.0003)
            camera_x = (2 * (int(u) + .5 - dx) / w - 1) * 8
            camera_y = (1 - 2 * (int(v) + .5 + dy) / h) * 4
            self.assertAlmostEqual(height, .6 * camera_x + .8 * camera_y, delta=.000003)
            self.assertLess(drift, .0003)


if __name__ == "__main__":
    unittest.main()
