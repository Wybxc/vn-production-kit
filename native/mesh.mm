// Invoke through `vnkit mesh`. Python sends static geometry once, then one pose
// per frame. This worker replies with a premultiplied RGBA8 image for each pose.
#include "gpu.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <map>
#include <numeric>
using std::array;
using std::max;
using std::min;
using std::vector;

using Tex = id<MTLTexture>;
using Pipe = id<MTLRenderPipelineState>;
using Buffer = id<MTLBuffer>;
using Encoder = id<MTLRenderCommandEncoder>;
using Vec = array<float, 4>;
using XYPair = array<float, 2>;

struct Params {
    Vec view, cell, color;
    array<int32_t, 4> flags;
};
static_assert(sizeof(Params) == 64);

template <typename T> void receive(T *value, size_t count = 1) {
    require(fread(value, sizeof(T), count, stdin) == count, "Truncated mesh input");
}
uint32_t count(uint32_t limit, bool zero = false) {
    uint32_t n = 0;
    receive(&n);
    require((zero || n > 0) && n <= limit, "Invalid mesh count or index");
    return n;
}

struct Part {
    unsigned first, n, tex, flags;
    size_t offset, indices;
    int clip;
};

// Reserve a three-percent gutter around a mask to avoid sampling adjacent cells.
// The signed one-based cell number is also used by mesh.metal.
struct Box {
    float x = INFINITY, y = INFINITY, r = -INFINITY, b = -INFINITY;
    void add(XYPair p) {
        x = min(x, p[0]);
        r = max(r, p[0]);
        y = min(y, p[1]);
        b = max(b, p[1]);
    }
    Vec cell(size_t i) const {
        float u = 1.f / (8 * 1.06f * max(1e-5f, r - x));
        float v = 1.f / (8 * 1.06f * max(1e-5f, b - y));
        return {u, v, (i % 8 + .0283f) / 8 - x * u, (i / 8 + .0283f) / 8 - y * v};
    }
};

// Mode 0 composites over. Mode 1 adds light. Mode 2 multiplies destination RGB.
// Only the over pass changes silhouette coverage.
Pipe pipeline(id<MTLDevice> dev, id<MTLLibrary> lib, bool mask, int mode = 0) {
    auto desc = [MTLRenderPipelineDescriptor new];
    desc.vertexFunction = [lib newFunctionWithName:@"projectMesh"];
    desc.fragmentFunction = [lib newFunctionWithName:mask ? @"maskFragment" : @"paintFragment"];
    require(desc.vertexFunction && desc.fragmentFunction, "Missing mesh shader functions");
    auto a = desc.colorAttachments[0];
    a.pixelFormat = MTLPixelFormatRGBA8Unorm;
    a.blendingEnabled = YES;
    a.sourceRGBBlendFactor = mode == 2 ? MTLBlendFactorDestinationColor : MTLBlendFactorOne;
    a.destinationRGBBlendFactor = mode == 1 ? MTLBlendFactorOne : MTLBlendFactorOneMinusSourceAlpha;
    a.sourceAlphaBlendFactor = mode == 0 ? MTLBlendFactorOne : MTLBlendFactorZero;
    a.destinationAlphaBlendFactor =
        mode == 0 ? MTLBlendFactorOneMinusSourceAlpha : MTLBlendFactorOne;
    NSError *error = nil;
    auto pso = [dev newRenderPipelineStateWithDescriptor:desc error:&error];
    require(pso != nil, "Mesh pipeline", error);
    return pso;
}

Encoder begin(id<MTLCommandBuffer> cmd, Tex tex, Buffer points, Buffer coords) {
    auto pass = [MTLRenderPassDescriptor renderPassDescriptor];
    auto color = pass.colorAttachments[0];
    color.texture = tex;
    color.loadAction = MTLLoadActionClear;
    color.clearColor = MTLClearColorMake(0, 0, 0, 0);
    color.storeAction = MTLStoreActionStore;
    auto encoder = [cmd renderCommandEncoderWithDescriptor:pass];
    require(encoder != nil, "Cannot begin mesh render");
    [encoder setVertexBuffer:points offset:0 atIndex:0];
    [encoder setVertexBuffer:coords offset:0 atIndex:1];
    return encoder;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        require(argc == 4, "Usage: mesh mesh.metal width height");
        unsigned w = dimension(argv[2]), h = dimension(argv[3]);
        auto dev = MTLCreateSystemDefaultDevice();
        require(dev != nil, "No Metal device");
        auto lib = library(dev, argv[1]);
        auto queue = [dev newCommandQueue];
        require(queue != nil, "Command queue");
        Pipe matte = pipeline(dev, lib, true);
        Pipe modes[] = {pipeline(dev, lib, false), pipeline(dev, lib, false, 1),
                        pipeline(dev, lib, false, 2)};
        Tex target = texture(dev, w, h, MTLTextureUsageRenderTarget);
        Tex masks =
            texture(dev, 2048, 2048, MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead);
        uint32_t frames = count(10000000), vertices = count(3000000), parts = count(50000),
                 textures = count(32);
        Vec view;
        receive(&view);
        vector<uint8_t> pixels;
        vector<Tex> atlas;
        for (unsigned i = 0; i < textures; i++) {
            unsigned width = count(8192), height = count(8192);
            pixels.resize(width * height * 4);
            receive(pixels.data(), pixels.size());
            Tex img = texture(dev, width, height, MTLTextureUsageShaderRead);
            [img replaceRegion:MTLRegionMake2D(0, 0, width, height)
                   mipmapLevel:0
                     withBytes:pixels.data()
                   bytesPerRow:4 * width];
            atlas.push_back(img);
        }
        std::map<vector<unsigned>, int> lookup;
        vector<vector<unsigned>> groups;
        vector<Part> meshes;
        vector<XYPair> uv(vertices);
        vector<uint32_t> indices;
        unsigned first = 0;
        for (unsigned i = 0; i < parts; i++) {
            unsigned n = count(vertices, true), tex = count(textures - 1, true),
                     flags = count(255, true);
            unsigned ni = count(12000000, true), nm = count(parts, true);
            require(first + n <= vertices && ni % 3 == 0 && (flags & 3) != 3,
                    "Unsupported draw data");
            receive(uv.data() + first, n);
            Part p{first, n, tex, flags, indices.size(), ni, 0};
            require(indices.size() + ni <= 24000000, "Mesh index count too large");
            indices.resize(indices.size() + ni);
            if (ni)
                receive(indices.data() + p.offset, ni);
            for (size_t j = p.offset; j < indices.size(); j++) {
                require(indices[j] < n, "Invalid triangle index");
                indices[j] += first;
            }
            if (nm) {
                vector<unsigned> ids(nm);
                receive(ids.data(), nm);
                for (auto id : ids)
                    require(id < parts, "Invalid mask id");
                std::sort(ids.begin(), ids.end());
                if (!lookup.count(ids)) {
                    require(groups.size() < 64, "Too many distinct clipping masks");
                    groups.push_back(ids);
                    lookup[ids] = int(groups.size());
                }
                p.clip = lookup.at(ids) * ((flags & 8) ? -1 : 1);
            }
            first += n;
            meshes.push_back(p);
        }
        require(first == vertices && !indices.empty(), "Mesh size mismatch");
        Buffer vb = [dev newBufferWithLength:sizeof(XYPair) * vertices
                                     options:MTLResourceStorageModeShared];
        Buffer tb = [dev newBufferWithBytes:uv.data()
                                     length:sizeof(XYPair) * vertices
                                    options:MTLResourceStorageModeShared];
        Buffer ib = [dev newBufferWithBytes:indices.data()
                                     length:4 * indices.size()
                                    options:MTLResourceStorageModeShared];
        require(vb && tb && ib, "Cannot allocate mesh buffers");
        auto draw = [&](Encoder enc, const Part &p, const Params &params) {
            if (!p.indices)
                return;
            [enc setVertexBytes:&params length:sizeof(params) atIndex:2];
            [enc setFragmentTexture:atlas[p.tex] atIndex:0];
            [enc drawIndexedPrimitives:MTLPrimitiveTypeTriangle
                            indexCount:p.indices
                             indexType:MTLIndexTypeUInt32
                           indexBuffer:ib
                     indexBufferOffset:p.offset * 4];
        };
        vector<float> opacity(parts), order(parts);
        vector<Vec> colors(parts), cells(groups.size());
        vector<unsigned> sorted(parts);
        for (unsigned f = 0; f < frames; f++) {
            @autoreleasepool {
                auto xy = static_cast<XYPair *>(vb.contents);
                receive(xy, vertices);
                receive(opacity.data(), parts);
                receive(order.data(), parts);
                receive(colors.data(), parts);
                for (float z : order)
                    require(std::isfinite(z), "Invalid mesh sort key");
                auto cmd = [queue commandBuffer];
                auto m = begin(cmd, masks, vb, tb);
                [m setRenderPipelineState:matte];
                for (size_t k = 0; k < groups.size(); k++) {
                    Box box;
                    for (auto id : groups[k]) {
                        auto &p = meshes[id];
                        for (unsigned i = 0; i < p.n; i++)
                            box.add(xy[p.first + i]);
                    }
                    require(std::isfinite(box.x), "Empty clipping group");
                    cells[k] = box.cell(k);
                    for (auto id : groups[k])
                        draw(m, meshes[id], Params{cells[k], {}, {1, 1, 1, 1}, {}});
                }
                [m endEncoding];
                std::iota(sorted.begin(), sorted.end(), 0);
                // Use the animated order. Preserve input order to break ties deterministically.
                std::stable_sort(sorted.begin(), sorted.end(),
                                 [&](auto a, auto b) { return order[a] < order[b]; });
                auto e = begin(cmd, target, vb, tb);
                [e setFragmentTexture:masks atIndex:1];
                for (auto id : sorted) {
                    const Part &p = meshes[id];
                    float a = std::clamp(opacity[id], 0.f, 1.f);
                    if (a < .0003f || !p.indices)
                        continue;
                    [e setRenderPipelineState:modes[p.flags & 3]];
                    Vec cell = p.clip ? cells[std::abs(p.clip) - 1] : Vec{};
                    Vec color = colors[id];
                    color[3] = a;
                    draw(e, p, Params{view, cell, color, {p.clip, 0, 0, 0}});
                }
                [e endEncoding];
                execute(cmd);
                writePixels(target, pixels);
            }
        }
        return 0;
    }
}
