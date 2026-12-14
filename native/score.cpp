// Offline renderer for the engraved recital. It renders only the current
// note-head masks and a moving translucent playhead over each vector page.
// Build with `make -C "$KIT" score` and call through `vnkit recital`. For a raw preview use
// "$KIT/build/score" pages new.h264 2 15 30 60 to encode 60 frames starting at frame 30.
// The input format is documented in references/score.md. The output must not exist.
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <png.h>
#include <stdexcept>
#include <string>
#include <vector>
#include <x264.h>
using namespace std;
using byte_t = unsigned char;
using V = vector<byte_t>;
void need(bool ok, const string &m) {
    if (!ok)
        throw runtime_error(m);
}
int W = 0, H = 0, FR = 0, total = 0, mbw = 0, mbh = 0;
static V gray(const string &path) {
    png_image pic{};
    pic.version = PNG_IMAGE_VERSION;
    need(png_image_begin_read_from_file(&pic, path.c_str()), "reading " + path);
    need((int)pic.width == W && (int)pic.height == H, "size " + path);
    pic.format = PNG_FORMAT_GRAY;
    V out(PNG_IMAGE_SIZE(pic));
    need(png_image_finish_read(&pic, nullptr, out.data(), 0, nullptr), "png " + path);
    png_image_free(&pic);
    return out;
}
struct Box {
    int l, t, r, b;
};
// Key frames are absolute, with an exclusive end. The rectangle uses page pixels.
struct Key {
    int f0, f1;
    float x0, y0, x1, y1;
};
struct Page {
    int n, a, b;
    vector<Key> keys;
};
struct Mark {
    float x, t, b, w;
};
int low(float x, int w) {
    return clamp(int(floor(x)) & ~1, 0, w);
}
int high(float x, int w) {
    return clamp((int(ceil(x)) + 1) & ~1, 0, w);
}
Box domain(float l, float t, float w, float h) {
    return {low(l, W), low(t, H), high(w, W), high(h, H)};
}
float coverage(float z, float l, float r) {
    return max(0.f, min(z + 1, r) - max(z, l));
}
inline byte_t mix(byte_t a, int b, int k) {
    return (a * (256 - k) + b * k + 128) >> 8;
}
inline float sat(float s) {
    return clamp(s, 0.f, 1.f);
}
struct Plate {
    V paper, mask, maskUv;
    x264_picture_t pic{};
    byte_t *y, *u, *v;
    vector<Box> dirt;
    Plate() {
        need(0 == x264_picture_alloc(&pic, X264_CSP_I420, W, H), "alloc");
        need(pic.img.i_stride[0] == W && pic.img.i_stride[1] == W / 2, "stride");
        y = pic.img.plane[0];
        u = pic.img.plane[1];
        v = pic.img.plane[2];
    }
    ~Plate() { x264_picture_clean(&pic); }
    void load(const string &root, int num) {
        char name[32];
        snprintf(name, sizeof(name), "/%02d", num);
        paper = gray(root + name + ".png");
        mask = gray(root + name + "h.png");
        // Neutral BT.709 paper. Preserve fine Leland stems in luma.
        for (int j = 0; j < W * H; j++) {
            paper[j] = 16 + (paper[j] * 219 + 127) / 255;
            mask[j] = 255 - mask[j];
        }
        maskUv.resize(W * H / 4);
        for (int j = 0; j < H; j += 2)
            for (int i = 0; i < W; i += 2) {
                const byte_t *r = mask.data() + W * j + i;
                maskUv[(j / 2) * (W / 2) + i / 2] = (r[0] + r[1] + r[W] + r[W + 1] + 2) / 4;
            }
        memcpy(y, paper.data(), W * H);
        memset(u, 128, W * H / 4);
        memset(v, 128, W * H / 4);
        dirt.clear();
    }
    void mark(const Box &r) {
        int x0 = max(0, (r.l - 3) / 16), x1 = min(mbw, (r.r + 18) / 16);
        for (int k = max(0, (r.t - 3) / 16); k < min(mbh, (r.b + 18) / 16); k++)
            memset(pic.prop.mb_info + k * mbw + x0, 0, x1 - x0);
    }
    // Restore only areas touched by the previous cursor and note highlights. Mark the
    // same macroblocks as changed before reusing the static paper with x264.
    void clean(bool newpage) {
        pic.prop.mb_info = (byte_t *)malloc(mbw * mbh);
        need(pic.prop.mb_info != nullptr, "macroblock allocation");
        pic.prop.mb_info_free = free;
        memset(pic.prop.mb_info, newpage ? 0 : X264_MBINFO_CONSTANT, mbw * mbh);
        for (const auto &r : dirt) {
            mark(r);
            for (int j = r.t; j < r.b; j++)
                memcpy(y + W * j + r.l, paper.data() + W * j + r.l, r.r - r.l);
            for (int j = r.t / 2; j < r.b / 2; j++) {
                memset(u + W / 2 * j + r.l / 2, 128, (r.r - r.l) / 2);
                memset(v + W / 2 * j + r.l / 2, 128, (r.r - r.l) / 2);
            }
        }
        dirt.clear();
    }
    void cursor(Mark s, float opacity) {
        const float left = s.x - s.w * .5f, right = s.x + s.w * .5f;
        Box r = domain(left - 1, s.t - 1, right + 1, s.b + 1);
        mark(r);
        dirt.push_back(r);
        // One low-contrast blue bar behind the notation. Subpixel edges.
        vector<int> cols(r.r - r.l);
        for (int i = r.l; i < r.r; i++) {
            float k = .245f * coverage(i, left, right);
            cols[i - r.l] = round(k * opacity * 256);
        }
        for (int j = r.t; j < r.b; j += 2) {
            float c = coverage(j, s.t, s.b), d = coverage(j + 1, s.t, s.b);
            int offset = j * W, uv = j / 2 * (W / 2);
            for (int i = r.l; i < r.r; i += 2) {
                int a = cols[i - r.l], b = cols[i - r.l + 1];
                int c0 = int(a * c + .5f), c1 = int(b * c + .5f), c2 = int(a * d + .5f),
                    c3 = int(b * d + .5f);
                int t = offset + i, idx = uv + i / 2;
                byte_t &A = y[t], &B = y[t + 1], &C = y[t + W], &D = y[t + W + 1];
                int k = ((A - 16) * c0 + (B - 16) * c1 + (C - 16) * c2 + (D - 16) * c3 + 438) / 876;
                A -= ((A - 16) * c0 * 133 + 32768) >> 16;
                B -= ((B - 16) * c1 * 133 + 32768) >> 16;
                C -= ((C - 16) * c2 * 133 + 32768) >> 16;
                D -= ((D - 16) * c3 * 133 + 32768) >> 16;
                u[idx] = 128 + ((70 * k + 128) >> 8);
                v[idx] = 128 - ((61 * k + 128) >> 8);
            }
        }
    }
    void tone(const Key &m, int frame) {
        // A short release avoids a flash when notes are tied across a beat.
        float strength = min(1.f, (m.f1 - frame) / 2.f);
        float pulse = sat(1.f - (frame - m.f0) / 8.f);
        int k = int(strength * 256.f + .5f);
        Box r = domain(m.x0 - .1f, m.y0 - .1f, m.x1 + .1f, m.y1 + .1f);
        mark(r);
        dirt.push_back(r);
        int luma = 95 + int(13 * pulse), cb = 194 + int(4 * pulse), cr = 79 - int(4 * pulse);
        for (int j = r.t; j < r.b; j += 2)
            for (int i = r.l; i < r.r; i += 2) {
                int q = j / 2 * (W / 2) + i / 2;
                int alpha = (k * maskUv[q] + 127) / 255;
                if (!alpha)
                    continue;
                u[q] = mix(u[q], cb, alpha);
                v[q] = mix(v[q], cr, alpha);
                int off = j * W + i;
                for (int a : {off, off + 1, off + W, off + W + 1}) {
                    // The original black head is already composited on the page.
                    y[a] = min(235, int(y[a]) + ((luma - 26) * mask[a] * k + 32768) / 65536);
                }
            }
    }
};
int main(int argc, char **argv) {
    try {
        need(argc >= 3, "score <score-dir> <file.h264> [threads] [qp] [first] "
                        "[count] [preset]");
        auto number = [](const char *s, int lo, int hi) {
            string text(s);
            size_t end = 0;
            int n = stoi(text, &end);
            need(end == text.size() && n >= lo && n <= hi, "bad integer argument");
            return n;
        };
        string root = argv[1];
        ifstream data(root + "/sync.txt");
        int np = 0;
        data >> W >> H >> FR >> total >> np;
        need(data && np > 0 && np <= 50000 && total >= np && total <= 10000000 && W >= 32 &&
                 H >= 32 && W <= 8192 && H <= 8192 && !(W % 2 || H % 2) && FR > 0 && FR <= 240,
             "invalid score dimensions, length or rate");
        mbw = (W + 15) / 16;
        mbh = (H + 15) / 16;
        vector<Page> pages(np);
        int last = 0, index = 0, totalKeys = 0;
        for (auto &s : pages) {
            int count = 0;
            data >> s.n >> s.a >> s.b >> count;
            need(data && s.n == index++ && s.a == last && s.a < s.b && s.b <= total && count >= 0 &&
                     count <= 1000000 && (totalKeys += count) < 10000000,
                 "invalid page interval");
            last = s.b;
            s.keys.resize(count);
            for (auto &k : s.keys) {
                data >> k.f0 >> k.f1 >> k.x0 >> k.y0 >> k.x1 >> k.y1;
                need(data && k.f0 >= 0 && k.f0 < k.f1 && k.f1 <= total && k.x0 >= 0 &&
                         k.x0 < k.x1 && k.x1 <= W && k.y0 >= 0 && k.y0 < k.y1 && k.y1 <= H,
                     "invalid note range or rectangle");
            }
        }
        vector<Mark> moves(pages.back().b);
        for (auto &s : moves) {
            data >> s.x >> s.t >> s.b >> s.w;
            need(data && s.x >= 0 && s.x <= W && s.t >= 0 && s.t < s.b && s.b <= H && s.w > 0 &&
                     s.w <= W,
                 "invalid cursor");
        }
        data >> ws;
        need(data.eof(), "unexpected trailing data");
        int first = argc > 5 ? number(argv[5], 0, total - 1) : 0;
        int end = argc > 6 ? min(total, first + number(argv[6], 1, total)) : total;
        int rate = argc > 4 ? number(argv[4], 0, 51) : 15;
        x264_param_t enc{};
        const char *preset = argc > 7 ? argv[7] : "veryfast";
        need(x264_param_default_preset(&enc, preset, "zerolatency") >= 0, "preset");
        enc.i_width = W;
        enc.i_height = H;
        enc.i_csp = X264_CSP_I420;
        enc.i_fps_num = FR;
        enc.i_fps_den = 1;
        enc.i_timebase_num = 1;
        enc.i_timebase_den = FR;
        enc.b_vfr_input = 0;
        enc.i_threads = argc > 3 ? number(argv[3], 1, 32) : 6;
        enc.b_sliced_threads = 0;
        enc.i_bframe = 0;
        enc.i_sync_lookahead = 0;
        enc.i_frame_reference = 1;
        enc.i_keyint_max = FR * 6;
        enc.i_keyint_min = 1;
        enc.i_scenecut_threshold = 0;
        enc.b_repeat_headers = 1;
        enc.b_annexb = 1;
        enc.b_aud = 1;
        enc.vui.i_sar_width = 1;
        enc.vui.i_sar_height = 1;
        enc.vui.b_fullrange = 0;
        enc.vui.i_colorprim = 1;
        enc.vui.i_transfer = 1;
        enc.vui.i_colmatrix = 1;
        enc.analyse.b_mb_info = 1;
        enc.rc.i_rc_method = X264_RC_CQP;
        enc.rc.i_qp_constant = rate;
        enc.rc.f_ip_factor = 1.2;
        enc.rc.i_lookahead = 0;
        enc.i_deblocking_filter_alphac0 = -1;
        enc.i_deblocking_filter_beta = -1;
        enc.i_log_level = X264_LOG_WARNING;
        enc.b_open_gop = 0;
        need(x264_param_apply_profile(&enc, "high") >= 0, "H.264 high profile");
        x264_t *codec = x264_encoder_open(&enc);
        need(codec, "could not init x264");
        FILE *fp = fopen(argv[2], "wbx");
        need(fp, "couldn't open destination");
        x264_picture_t out{};
        int encoded = 0;
        uint64_t bytes = 0;
        auto encode = [&](x264_picture_t *in) {
            x264_nal_t *nal = nullptr;
            int count = 0;
            int len = x264_encoder_encode(codec, &nal, &count, in, &out);
            need(len >= 0, "encoder error");
            if (len > 0) {
                need(fwrite(nal[0].p_payload, 1, len, fp) == size_t(len), "write error");
                encoded++;
                bytes += len;
            }
        };
        auto beg = chrono::steady_clock::now();
        auto report = [&]() {
            double sec = chrono::duration<double>(chrono::steady_clock::now() - beg).count();
            fprintf(stderr, "%s: %d / %d frames, %.1fs (%.1f fps), %.2f MB\n", root.c_str(),
                    encoded, end - first, sec, encoded / sec, bytes / 1e6);
            fflush(stderr);
        };
        Plate p;
        int pg = -1;
        for (int frame = first; frame < end; frame++) {
            int last = pg;
            while (pg + 1 < np && pages[pg + 1].a <= frame)
                pg++;
            bool turn = last != pg;
            if (turn)
                p.load(root, pg);
            p.clean(turn);
            int decay = int(moves.size()) - frame;
            if (decay >= 1)
                p.cursor(moves[frame], 1.f);
            else if (decay > -14)
                p.cursor(moves.back(), sat(1.f + decay / 14.f));
            for (auto &m : pages[pg].keys)
                if (m.f0 <= frame && frame < m.f1)
                    p.tone(m, frame);
            p.pic.i_type = turn ? X264_TYPE_IDR : X264_TYPE_AUTO;
            p.pic.i_pts = frame - first;
            encode(&p.pic);
            if ((frame - first + 1) % 900 == 0)
                report();
        }
        while (x264_encoder_delayed_frames(codec))
            encode(nullptr);
        x264_encoder_close(codec);
        need(fclose(fp) == 0, "close failed");
        report();
        need(encoded == end - first, "frame count mismatch");
        return 0;
    } catch (const exception &ex) {
        cerr << ex.what() << endl;
        return 1;
    }
}
