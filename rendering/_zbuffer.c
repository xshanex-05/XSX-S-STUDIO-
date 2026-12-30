/* XSX Studio depth-buffered triangle rasterizer.
 *
 * True per-pixel z-buffer (not painter sort): every fragment tests
 * its perspective-interpolated inverse depth  w = 1/(cam_dist - z)
 * against the depth buffer; larger w = nearer the camera and wins.
 * Colour is Gouraud-interpolated perspective-correctly
 * (interp(colour*w) / interp(w)).
 *
 * Compiled on demand by rendering/mesh_renderer.py:
 *   cc -O3 -shared -fPIC -o _zbuffer.so _zbuffer.c
 * A pure-numpy fallback in mesh_renderer.py implements the identical
 * algorithm when no C compiler is available.
 */
#include <math.h>
#include <stddef.h>
#include <string.h>

static float edge(float ax, float ay, float bx, float by,
                  float px, float py) {
    return (px - ax) * (by - ay) - (py - ay) * (bx - ax);
}

/* xy:  (ntri,3,2) screen coords;  w: (ntri,3) inverse depth;
 * col: (ntri,3,3) per-vertex RGB 0..255;
 * img: (H,W,3) uint8 in/out;  depth: (H,W) float32 in/out (init 0). */
void rasterize(const float *xy, const float *w, const float *col,
               int ntri, unsigned char *img, float *depth,
               int W, int H) {
    for (int t = 0; t < ntri; t++) {
        const float *p = xy + t * 6;
        const float *wv = w + t * 3;
        const float *cv = col + t * 9;
        float x0 = p[0], y0 = p[1], x1 = p[2], y1 = p[3];
        float x2 = p[4], y2 = p[5];
        float area = edge(x0, y0, x1, y1, x2, y2);
        if (fabsf(area) < 1e-9f) continue;
        float inv_area = 1.0f / area;
        int minx = (int)floorf(fminf(x0, fminf(x1, x2)));
        int maxx = (int)ceilf(fmaxf(x0, fmaxf(x1, x2)));
        int miny = (int)floorf(fminf(y0, fminf(y1, y2)));
        int maxy = (int)ceilf(fmaxf(y0, fmaxf(y1, y2)));
        if (minx < 0) minx = 0;
        if (miny < 0) miny = 0;
        if (maxx > W - 1) maxx = W - 1;
        if (maxy > H - 1) maxy = H - 1;
        for (int y = miny; y <= maxy; y++) {
            float py = y + 0.5f;
            unsigned char *row = img + (size_t)y * W * 3;
            float *drow = depth + (size_t)y * W;
            for (int x = minx; x <= maxx; x++) {
                float px = x + 0.5f;
                float b0 = edge(x1, y1, x2, y2, px, py) * inv_area;
                float b1 = edge(x2, y2, x0, y0, px, py) * inv_area;
                float b2 = 1.0f - b0 - b1;
                if (b0 < 0.0f || b1 < 0.0f || b2 < 0.0f) continue;
                float iw = b0 * wv[0] + b1 * wv[1] + b2 * wv[2];
                if (iw <= drow[x]) continue;   /* depth test */
                drow[x] = iw;
                float s = 1.0f / iw;
                for (int c = 0; c < 3; c++) {
                    float v = (b0 * wv[0] * cv[c] +
                               b1 * wv[1] * cv[3 + c] +
                               b2 * wv[2] * cv[6 + c]) * s;
                    if (v < 0.0f) v = 0.0f;
                    if (v > 255.0f) v = 255.0f;
                    row[x * 3 + c] = (unsigned char)(v + 0.5f);
                }
            }
        }
    }
}

/* Translucent pass (scene v3): same algorithm as the NumPy
 * fallback in mesh_renderer.py, operation for operation, so the
 * two paths agree byte for byte (compiled -ffp-contract=off).
 * Triangles arrive pre-sorted far-to-near via `order` (stable
 * argsort of mean inverse depth, computed in Python on both
 * paths); depth is TESTED against the opaque buffer but never
 * written, colour/alpha are perspective-correct, src-over blend.
 * xy (ntri,3,2), w (ntri,3), col (ntri,3,3), alpha (ntri,3),
 * order (ntri) int32, img (H,W,3) uint8 in/out, depth (H,W). */
void rasterize_translucent(const float *xy, const float *w,
                           const float *col, const float *alpha,
                           const int *order, int ntri,
                           unsigned char *img, const float *depth,
                           int W, int H) {
    for (int oi = 0; oi < ntri; oi++) {
        int t = order[oi];
        const float *p = xy + t * 6;
        const float *wv = w + t * 3;
        const float *cv = col + t * 9;
        const float *av = alpha + t * 3;
        if (fmaxf(av[0], fmaxf(av[1], av[2])) <= 0.001f) continue;
        float x0 = p[0], y0 = p[1], x1 = p[2], y1 = p[3];
        float x2 = p[4], y2 = p[5];
        if (fabsf((x2 - x0) * (y1 - y0)
                  - (y2 - y0) * (x1 - x0)) < 1e-9f)
            continue;
        int minx = (int)floorf(fminf(x0, fminf(x1, x2)));
        int maxx = (int)ceilf(fmaxf(x0, fmaxf(x1, x2)));
        int miny = (int)floorf(fminf(y0, fminf(y1, y2)));
        int maxy = (int)ceilf(fmaxf(y0, fmaxf(y1, y2)));
        if (minx < 0) minx = 0;
        if (miny < 0) miny = 0;
        if (maxx > W - 1) maxx = W - 1;
        if (maxy > H - 1) maxy = H - 1;
        float d0 = (x0 - x1) * (y2 - y1) - (y0 - y1) * (x2 - x1);
        float d1 = (x1 - x2) * (y0 - y2) - (y1 - y2) * (x0 - x2);
        for (int y = miny; y <= maxy; y++) {
            float py = y + 0.5f;
            unsigned char *row = img + (size_t)y * W * 3;
            const float *drow = depth + (size_t)y * W;
            for (int x = minx; x <= maxx; x++) {
                float px = x + 0.5f;
                float b0 = ((px - x1) * (y2 - y1)
                            - (py - y1) * (x2 - x1)) / d0;
                float b1 = ((px - x2) * (y0 - y2)
                            - (py - y2) * (x0 - x2)) / d1;
                float b2 = 1.0f - b0 - b1;
                if (b0 < 0.0f || b1 < 0.0f || b2 < 0.0f) continue;
                float iw = b0 * wv[0] + b1 * wv[1] + b2 * wv[2];
                if (!(iw > drow[x])) continue;  /* test, no write */
                float inv = 1.0f / fmaxf(iw, 1e-12f);
                float a = (b0 * wv[0] * av[0] + b1 * wv[1] * av[1]
                           + b2 * wv[2] * av[2]) * inv;
                if (!(a > 0.001f)) continue;
                for (int c = 0; c < 3; c++) {
                    float src = (b0 * wv[0] * cv[c]
                                 + b1 * wv[1] * cv[3 + c]
                                 + b2 * wv[2] * cv[6 + c]) * inv;
                    float v = src * a
                        + (float)row[x * 3 + c] * (1.0f - a) + 0.5f;
                    if (v < 0.0f) v = 0.0f;
                    if (v > 255.0f) v = 255.0f;
                    row[x * 3 + c] = (unsigned char)v;
                }
            }
        }
    }
}
