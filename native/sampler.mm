// Build with `make -C "$KIT" sampler`, then run from the film directory.
// vnkit exs theme.mid take.wav --track 1 --instrument local/piano.exs
// The worker writes interleaved stereo float32 at 48 kHz to stdout.
#import <AVFoundation/AVFoundation.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <string>
#include <vector>
using namespace std;
void check(BOOL ok, NSError *er, const char *step) {
    if (!ok) {
        fprintf(stderr, "%s: %s\n", step, er ? er.description.UTF8String : "failed");
        exit(3);
    }
}
int main(int argc, char **argv) {
    @autoreleasepool {
        @try {
            if (argc != 3) {
                fprintf(stderr, "usage: sampler path.exs events.txt > stereo.f32\n");
                return 2;
            }
            int64_t frames = 0, count = 0;
            ifstream input(argv[2]);
            if (!(input >> frames >> count) || frames < 1 || frames > 48000LL * 86400 ||
                count < 1 || count > 10000000)
                return 2;
            // Each text row carries an absolute sample frame and three MIDI fields.
            // Opcodes 1..4 mean note-on, note-off, controller and unsigned pitch bend.
            struct Event {
                int64_t sample;
                int op, a, b;
            };
            vector<Event> events;
            int64_t prev = 0;
            for (int64_t i = 0; i < count; i++) {
                Event e{};
                if (!(input >> e.sample >> e.op >> e.a >> e.b) || e.sample < prev ||
                    e.sample >= frames || e.op < 1 || e.op > 4 || e.a < 0 ||
                    e.a > (e.op == 4 ? 16383 : 127) || e.b < 0 || e.b > 127) {
                    fprintf(stderr, "Invalid event %lld\n", i);
                    return 2;
                }
                events.push_back(e);
                prev = e.sample;
            }
            input >> ws;
            if (!input.eof())
                return 2;
            AVAudioEngine *engine = [AVAudioEngine new];
            AVAudioUnitSampler *inst = [AVAudioUnitSampler new];
            NSError *error = nil;
            AVAudioFormat *fmt = [[AVAudioFormat alloc] initStandardFormatWithSampleRate:48000.0
                                                                                channels:2];
            [engine attachNode:inst];
#if __MAC_OS_X_VERSION_MAX_ALLOWED >= 270000
            if (@available(macOS 27.0, *)) {
                BOOL route = [engine connect:inst to:engine.mainMixerNode format:fmt error:&error];
                check(route, error, "connect");
            } else
#endif
            {
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
                [engine connect:inst to:engine.mainMixerNode format:fmt];
#pragma clang diagnostic pop
            }
            BOOL ok = [engine enableManualRenderingMode:AVAudioEngineManualRenderingModeOffline
                                                 format:fmt
                                      maximumFrameCount:2048
                                                  error:&error];
            check(ok, error, "manual");
            NSURL *url = [NSURL fileURLWithPath:[NSString stringWithUTF8String:argv[1]]];
            ok = [inst loadInstrumentAtURL:url error:&error];
            check(ok, error, "load");
            inst.overallGain = 0;
            [engine prepare];
            ok = [engine startAndReturnError:&error];
            check(ok, error, "start");
            AVAudioPCMBuffer *buf = [[AVAudioPCMBuffer alloc] initWithPCMFormat:fmt
                                                                  frameCapacity:2048];
            vector<float> out(4096);
            int64_t pos = 0;
            size_t index = 0;
            int attempts = 0;
            double peak = 0;
            while (pos < frames) {
                // Dispatch every same-sample event before rendering the next audio block.
                while (index < events.size() && events[index].sample == pos) {
                    auto e = events[index++];
                    switch (e.op) {
                    case 1:
                        [inst startNote:e.a withVelocity:e.b onChannel:0];
                        break;
                    case 2:
                        [inst stopNote:e.a onChannel:0];
                        break;
                    case 3:
                        [inst sendController:e.a withValue:e.b onChannel:0];
                        break;
                    case 4:
                        [inst sendPitchBend:e.a onChannel:0];
                        break;
                    }
                }
                int64_t next = index < events.size() ? events[index].sample : frames;
                auto chunk = static_cast<AVAudioFrameCount>(min<int64_t>(2048, next - pos));
                AVAudioEngineManualRenderingStatus status = [engine renderOffline:chunk
                                                                         toBuffer:buf
                                                                            error:&error];
                if (status == AVAudioEngineManualRenderingStatusCannotDoInCurrentContext &&
                    attempts++ < 12)
                    continue;
                if (status != AVAudioEngineManualRenderingStatusSuccess || buf.frameLength == 0 ||
                    buf.frameLength > chunk) {
                    fprintf(stderr, "Render failure at sample %lld\n", pos);
                    return 4;
                }
                attempts = 0;
                for (unsigned i = 0; i < buf.frameLength; ++i)
                    for (int ch = 0; ch < 2; ++ch) {
                        float x = buf.floatChannelData[ch][i];
                        if (!isfinite(x))
                            return 5;
                        out[2 * i + ch] = x;
                        peak = max(peak, abs(double(x)));
                    }
                if (fwrite(out.data(), sizeof(float) * 2, buf.frameLength, stdout) !=
                    buf.frameLength)
                    return 6;
                pos += buf.frameLength;
            }
            [engine stop];
            if (peak < 1e-7) {
                fprintf(stderr, "Silent instrument\n");
                return 9;
            }
            return fflush(stdout) == 0 ? 0 : 6;
        } @catch (NSException *e) {
            fprintf(stderr, "Audio Unit unavailable: %s\n", e.reason.UTF8String);
            return 3;
        }
    }
}
