// Run via `vnkit build project.json build/take --metal "$KIT/build/stage"`.
// Change the host and the Python frame header together when adding parameters.
#include <metal_stdlib>
using namespace metal;

// Input images are display-referred RGBA8. The foreground has premultiplied
// alpha. Weather is measured on a virtual 1080-high plane.
constexpr sampler lin(coord::normalized, address::clamp_to_edge, filter::linear);
struct Params {
    float seconds, zoom, snowfall, light;
    float uploadBG, uploadFG, grade, reserved;
};

float2 h2(float2 p) {
    float3 p3 = fract(float3(p.xyx) * float3(.1031, .1030, .0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.xx + p3.yz) * p3.zy);
}
// spacing and size are virtual pixels. speed and wind use virtual pixels per second.
float flurries(float2 resolution, float2 q, float t, float spacing, float speed, float wind,
               float size, float opacity) {
    float2 p = q * resolution;
    p.x += wind * t + 12 * sin(p.y * .004 + t * .72);
    p.y -= speed * t;
    p /= spacing;
    float2 cell = floor(p), r = h2(cell), u = fract(p) - r * .76 - .12;
    u.x += .05 * sin(1.9 * t + 6.28 * r.x);
    u.y += .033 * cos(1.3 * t + 6 * r.y);
    float dist = length(float2(u.x + u.y * min(.48f, wind / speed * .55f), u.y * .82)) * spacing;
    float d = size * (.35 + r.y * .85);
    return opacity * (1 - smoothstep(.0, d, dist)) * (.27 + .73 * r.x);
}
float snow(float2 resolution, float2 q, float t, float w) {
    return flurries(resolution, q, t, 46, 39, w * 26, 2.9, .73) +
           flurries(resolution, q, t + 32, 79, 67, 43 * w, 5.1, .67) +
           flurries(resolution, q, t + 98, 135, 114, w * 85, 8, .48) +
           flurries(resolution, q, t + 63, 246, 145, w * 90, 17, .26);
}

// A level-8 Hald CLUT stores 64 cubed RGB entries in a 512 px square.
// Use a red-fastest flattened lattice. Each of the eight taps is addressed exactly.
float3 lutentry(texture2d<float> lut, uint3 p) {
    uint m = p.x + 64u * p.y + 4096u * p.z;
    return lut.read(uint2(m % 512u, m / 512u)).rgb;
}
float3 lookup(texture2d<float> lut, float3 a) {
    float3 b = saturate(a) * 63.;
    uint3 l = min(uint3(b), uint3(62u));
    float3 t = b - float3(l);
    float3 x = mix(lutentry(lut, l), lutentry(lut, l + uint3(1, 0, 0)), t.r);
    float3 y = mix(lutentry(lut, l + uint3(0, 1, 0)), lutentry(lut, l + uint3(1, 1, 0)), t.r);
    float3 z = mix(lutentry(lut, l + uint3(0, 0, 1)), lutentry(lut, l + uint3(1, 0, 1)), t.r);
    float3 w = mix(lutentry(lut, l + uint3(0, 1, 1)), lutentry(lut, l + uint3(1, 1, 1)), t.r);
    return mix(mix(x, y, t.g), mix(z, w, t.g), t.b);
}

// Check coverage at growing distances along the ray. All samples clamp at
// the frame boundary, so a close-up cannot develop a rim across the cut.
float rimExposure(texture2d<float> material, float2 p, float2 step, float2 n, float2 L,
                  float aspect) {
    float2 across = float2(-step.y / aspect, step.x * aspect);
    float exposure = .30 * (1. - material.sample(lin, p + step * .009).a);
    exposure += .248 * (1. - material.sample(lin, p + step * .027).a);
    exposure += .205 * (1. - material.sample(lin, p + step * .057).a);
    exposure += .131 * (1. - material.sample(lin, p + step * .113 + across * .024).a);
    exposure += .116 * (1. - material.sample(lin, p + step * .158 - across * .026).a);
    return exposure * (.21 + .79 * smoothstep(-.21, .782, dot(n, L)));
}
float3 compressPeaks(float3 v) {
    float3 surplus = max(v - .91, 0.);
    return saturate(min(v, .91) + surplus / (1. + surplus * 10.9));
}

// Composite in display space. Snow is behind the foreground. Lighting affects only
// covered foreground pixels. The final grade precedes captions drawn by the host.
kernel void stage(texture2d<float> bg [[texture(0)]], texture2d<float> fg [[texture(1)]],
                  texture2d<float> lut [[texture(2)]],
                  texture2d<float, access::write> dest [[texture(3)]],
                  constant Params &params [[buffer(0)]], uint2 gid [[thread_position_in_grid]]) {
    if (gid.x >= dest.get_width() || gid.y >= dest.get_height())
        return;
    float2 size = float2(dest.get_width(), dest.get_height());
    float aspect = size.x / size.y;
    float2 xy = (float2(gid) + .5) / size;
    float2 q = (xy - .5) / params.zoom + .5;
    float3 background = bg.sample(lin, q).rgb;
    if (params.snowfall > 0) {
        float depth = snow(float2(aspect, 1.) * 1080., xy, params.seconds, 1.);
        background = mix(background, float3(.89, .95, 1.), saturate(params.snowfall * depth));
    }
    float4 layer = fg.sample(lin, q);
    if (params.light > 0 && layer.a > .0001) {
        float2 dx = float2(2, 0) / size, dy = float2(0, 2) / size;
        float2 n = float2(fg.sample(lin, q - dx).a - fg.sample(lin, q + dx).a,
                          fg.sample(lin, q - dy).a - fg.sample(lin, q + dy).a);
        n *= rsqrt(.0001 + dot(n, n));
        float2 dir = normalize(float2(.75, -.66));
        float2 ray = dir / float2(aspect, 1.);
        float rim = rimExposure(fg, q, ray, n, dir, aspect);
        float3 source = bg.sample(lin, q + ray * .075).rgb;
        float3 color = layer.rgb / layer.a;
        color += params.light * ((source - .5) * .105 + (.25 + .75 * source) * rim * .49);
        layer.rgb = compressPeaks(color) * layer.a;
    }
    float3 rgb = layer.rgb + background * (1. - layer.a);
    if (params.grade > 0)
        rgb = lookup(lut, rgb);
    dest.write(float4(rgb, 1.), gid);
}
