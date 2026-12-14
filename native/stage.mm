// Build with `make -C "$KIT" metal`. From the production directory run
// vnkit demo build/preview --metal "$KIT/build/stage"
// Each reply has width * height * 4 bytes. The caller reads it before the next request.
#include "gpu.hpp"
#include <cmath>
#include <cstring>

// Header, optional RGBA textures, then a blocking readback. No frame-sized temp
// files.
// Keep the eight floats in sync with stage.py and stage.metal. The first frame
// must supply both planes. Subsequent frames may reuse either texture.
struct Params {
    float seconds, zoom, snowfall, light;
    float uploadBG, uploadFG, grade, reserved;
};
static_assert(sizeof(Params) == 32);

void upload(id<MTLTexture> tex, std::vector<uint8_t> &buffer) {
    buffer.resize(tex.width * tex.height * 4);
    require(fread(buffer.data(), 1, buffer.size(), stdin) == buffer.size(), "Short input texture");
    [tex replaceRegion:MTLRegionMake2D(0, 0, tex.width, tex.height)
           mipmapLevel:0
             withBytes:buffer.data()
           bytesPerRow:tex.width * 4];
}

int main(int argc, char **argv) {
    @autoreleasepool {
        // Device discovery does not load the shader or consume any project data.
        if (argc == 2 && std::strcmp(argv[1], "--device") == 0) {
            auto device = MTLCreateSystemDefaultDevice();
            require(device != nil, "No Metal device");
            puts(device.name.UTF8String);
            return 0;
        }
        require(argc == 4, "Usage: stage shader.metal width height");
        unsigned w = dimension(argv[2]), h = dimension(argv[3]);
        auto dev = MTLCreateSystemDefaultDevice();
        require(dev != nil, "No Metal device");
        auto lib = library(dev, argv[1]);
        auto fn = [lib newFunctionWithName:@"stage"];
        require(fn != nil, "Missing stage kernel");
        NSError *err = nil;
        auto pso = [dev newComputePipelineStateWithFunction:fn error:&err];
        require(pso != nil, "Pipeline", err);
        auto queue = [dev newCommandQueue];
        require(queue != nil, "Command queue");
        auto bg = texture(dev, w, h, MTLTextureUsageShaderRead);
        auto fg = texture(dev, w, h, MTLTextureUsageShaderRead);
        auto lut = texture(dev, 512, 512, MTLTextureUsageShaderRead);
        auto out = texture(dev, w, h, MTLTextureUsageShaderWrite);
        std::vector<uint8_t> buffer;
        bool first = true, graded = false;
        while (true) {
            @autoreleasepool {
                Params hdr{};
                size_t got = fread(&hdr, 1, sizeof hdr, stdin);
                if (!got && feof(stdin))
                    break;
                require(got == sizeof hdr, "Short frame header");
                require(std::isfinite(hdr.seconds) && hdr.zoom >= 1 && hdr.zoom <= 8 &&
                            hdr.snowfall >= 0 && hdr.snowfall <= 1 && hdr.light >= 0 &&
                            hdr.light <= 1,
                        "Invalid frame parameters");
                if (first) {
                    require(hdr.uploadBG && hdr.uploadFG, "First frame needs both planes");
                    graded = hdr.grade > 0;
                    if (graded)
                        upload(lut, buffer);
                    first = false;
                }
                require((hdr.grade > 0) == graded, "LUT flag changed");
                if (hdr.uploadBG)
                    upload(bg, buffer);
                if (hdr.uploadFG)
                    upload(fg, buffer);
                auto cmd = [queue commandBuffer];
                auto enc = [cmd computeCommandEncoder];
                require(enc != nil, "Compute encoder");
                [enc setComputePipelineState:pso];
                [enc setTexture:bg atIndex:0];
                [enc setTexture:fg atIndex:1];
                [enc setTexture:lut atIndex:2];
                [enc setTexture:out atIndex:3];
                [enc setBytes:&hdr length:sizeof hdr atIndex:0];
                [enc dispatchThreadgroups:MTLSizeMake((w + 15) / 16, (h + 15) / 16, 1)
                    threadsPerThreadgroup:MTLSizeMake(16, 16, 1)];
                [enc endEncoding];
                execute(cmd);
                writePixels(out, buffer);
            }
        }
        return 0;
    }
}
