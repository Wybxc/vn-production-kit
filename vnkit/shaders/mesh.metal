// Use `vnkit mesh` with textures in slot order. Atlas pixels must be premultiplied.
// The vertex stage flips UV.y once. Do not pre-flip the texture files.
#include <metal_stdlib>
using namespace metal;

struct Transform {
    float4 view; // xy scale, xy offset to normalized output coordinates
    float4 cell; // xy scale, xy offset to normalized mask atlas
    float4 color;
    int4 flags; // x is signed, one-based mask cell
};
struct Varying {
    float4 pos [[position]];
    float2 uv, maskUV;
    float4 color;
    int clip [[flat]];
};
constexpr sampler linear(coord::normalized, address::clamp_to_edge, filter::linear);
vertex Varying projectMesh(uint i [[vertex_id]], const device packed_float2 *points [[buffer(0)]],
                           const device packed_float2 *texcoords [[buffer(1)]],
                           constant Transform &p [[buffer(2)]]) {
    float2 v = points[i];
    float2 xy = v * p.view.xy + p.view.zw;
    Varying g;
    g.pos = float4(xy * float2(2, -2) + float2(-1, 1), 0, 1);
    g.uv = float2(texcoords[i]) * float2(1, -1) + float2(0, 1);
    g.maskUV = v * p.cell.xy + p.cell.zw;
    g.color = p.color;
    g.clip = p.flags.x;
    return g;
}

// Draw the alpha of each mask source into its assigned atlas cell before painting.
fragment float4 maskFragment(Varying g [[stage_in]], texture2d<float> atlas [[texture(0)]]) {
    return float4(atlas.sample(linear, g.uv).a);
}

// A negative clip number inverts the mask. Zero bypasses masking entirely.
fragment float4 paintFragment(Varying g [[stage_in]], texture2d<float> atlas [[texture(0)]],
                              texture2d<float> mask [[texture(1)]]) {
    float4 v = atlas.sample(linear, g.uv);
    if (g.clip != 0) {
        // Do not sample an adjacent mask when a clipped mesh extends past its own
        // cell.
        float2 cell = float2((abs(g.clip) - 1) % 8, (abs(g.clip) - 1) / 8);
        float a = all(floor(g.maskUV * 8) == cell) ? mask.sample(linear, g.maskUV).r : 0.;
        v *= g.clip < 0 ? 1. - a : a;
    }
    v.rgb *= g.color.rgb;
    return v * g.color.a;
}
