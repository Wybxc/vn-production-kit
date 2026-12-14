// Shared helpers for both Metal workers. Compile with `make -C "$KIT" metal` on macOS.
// Keep diagnostics on stderr. Stdout carries only packed RGBA pixels.
#pragma once
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <vector>

inline void require(bool ok, const char *label, NSError *error = nil) {
    if (!ok) {
        fprintf(stderr, "%s%s%s\n", label, error ? ": " : "",
                error ? error.localizedDescription.UTF8String : "");
        exit(2);
    }
}

inline unsigned dimension(const char *text) {
    errno = 0;
    char *end = nullptr;
    long n = strtol(text, &end, 10);
    require(!errno && !*end && n >= 1 && n <= 8192, "Bad size (1..8192)");
    return static_cast<unsigned>(n);
}

inline NSString *string(const char *s) {
    NSString *value = [NSString stringWithUTF8String:s];
    require(value != nil, "Path must be UTF-8");
    return value;
}

inline id<MTLLibrary> library(id<MTLDevice> dev, const char *path) {
    NSError *err = nil;
    NSString *code =
        [NSString stringWithContentsOfFile:string(path) encoding:NSUTF8StringEncoding error:&err];
    require(code != nil, "Read shader", err);
    id<MTLLibrary> lib = [dev newLibraryWithSource:code options:nil error:&err];
    require(lib != nil, "Compile shader", err);
    return lib;
}

inline id<MTLTexture> texture(id<MTLDevice> dev, unsigned w, unsigned h, MTLTextureUsage use,
                              MTLPixelFormat format = MTLPixelFormatRGBA8Unorm) {
    auto desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format
                                                                   width:w
                                                                  height:h
                                                               mipmapped:NO];
    desc.usage = use;
    desc.storageMode = MTLStorageModeShared;
    id<MTLTexture> tex = [dev newTextureWithDescriptor:desc];
    require(tex != nil, "Cannot allocate a shared Metal texture");
    return tex;
}

inline void execute(id<MTLCommandBuffer> cmd) {
    [cmd commit];
    [cmd waitUntilCompleted];
    require(cmd.status == MTLCommandBufferStatusCompleted, "Metal command", cmd.error);
}

inline void writePixels(id<MTLTexture> img, std::vector<uint8_t> &buffer) {
    buffer.resize(img.width * img.height * 4);
    [img getBytes:buffer.data()
        bytesPerRow:img.width * 4
         fromRegion:MTLRegionMake2D(0, 0, img.width, img.height)
        mipmapLevel:0];
    require(fwrite(buffer.data(), 1, buffer.size(), stdout) == buffer.size() && fflush(stdout) == 0,
            "Cannot write frame");
}
