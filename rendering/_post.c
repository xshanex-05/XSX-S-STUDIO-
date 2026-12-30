/* XSX Studio render v5 post-pass core: shadow-map apply and
 * planar wet-ground reflection composite.
 *
 * Both passes are per-pixel loops over the camera depth buffer
 * that NumPy expressed as a dozen full-frame float32 temporaries
 * (measured 240-430ms + 350-580ms at 1080x1920 in v4).  One C
 * pass each, no temporaries, identical math to the NumPy
 * fallbacks in rendering/shadows.py and rendering/grade.py
 * (tests assert C vs fallback agreement on synthetic scenes).
 * Compiled on demand by rendering/post_core.py:
 *   cc -O3 -shared -fPIC -ffp-contract=off -o _post.so _post.c -lm
 * XSX_NO_C=1 disables it, same switch as the rasteriser.
 *
 * Render v6: the planar ripple/wetness fields are hash
 * value-noise fBm instead of two sine waves / a sine product.
 * The octave tables, integer hash and operation order below
 * mirror ripple_wetness_fields in rendering/grade.py exactly;
 * keep them in sync.
 *
 * Render v9: highlight-selective reflection gain and a
 * sharper smear core, both passed in params (grade.py
 * WET_HIGHLIGHT / WET_SMEAR_*); identical math to the NumPy
 * fallback, which now rounds like this core.
 */
#include <math.h>
#include <stddef.h>
#include <stdint.h>

/* ------------------------------------------------ shadow apply */

/* 16-tap Poisson-ish disk, unit radius: centre, inner ring,
 * outer ring.  Equal weights; the disk radius grows with the
 * occluder gap (PCSS-lite), so contact stays tight and the
 * head/coat shadow thrown metres across wet asphalt softens. */
static const float POISSON[16][2] = {
    { 0.00f,  0.00f},
    { 0.50f,  0.00f}, {-0.50f,  0.00f},
    { 0.00f,  0.50f}, { 0.00f, -0.50f},
    { 0.94f,  0.34f}, {-0.94f, -0.34f},
    {-0.94f,  0.34f}, { 0.94f, -0.34f},
    { 0.34f,  0.94f}, {-0.34f, -0.94f},
    {-0.34f,  0.94f}, { 0.34f, -0.94f},
    { 0.71f,  0.71f}, {-0.71f, -0.71f},
    {-0.71f,  0.71f}
};

/* Camera model shared with mesh_renderer.render_meshes:
 * screen = c + f*(p-c)/(cam_dist-z), depth stores 1/(cam_dist-z),
 * so world = (cx + col_k*dist, cy - row_k*dist, cam-dist). */

/* img (H,W,3) uint8 in/out; depth (H,W) float32 inverse depth;
 * smap (res,res) float32 light-space depth (0 = no caster,
 * else sd+radius); center/u/v/waxis: shadow basis (waxis =
 * direction TO the light, unit); params:
 *   [0] focal  [1] center_x  [2] center_y  [3] cam_dist
 *   [4] radius [5] bias_base [6] bias_slope (x texel x tan)
 *   [7] normal_offset_texels [8] strength
 *   [9] pcf_base_texels [10] pcf_gap_texels_per_unit
 *   [11] gap_floor [12] gap_scale
 * Returns number of pixels darkened by >2%. */
int xsx_apply_shadow(unsigned char *img, const float *depth,
                     int W, int H, const float *smap, int res,
                     const float *center, const float *u_axis,
                     const float *v_axis, const float *w_axis,
                     const float *params) {
    const float focal = params[0], cx = params[1], cy = params[2];
    const float cam = params[3], radius = params[4];
    const float bias_base = params[5], bias_slope = params[6];
    const float normal_off = params[7], strength = params[8];
    const float pcf_base = params[9], pcf_gap = params[10];
    const float gap_floor = params[11], gap_scale = params[12];
    const float texel = 2.0f * radius / (float)res;
    const float tint[3] = {1.0f, 0.96f, 0.86f};
    const float inv_focal = 1.0f / focal;
    const float fx_scale = 0.5f * (res - 1) / radius;
    const float fx_off = 0.5f * (res - 1);
    int darkened = 0;

    /* Poisson disk offsets quantised to 0.5 texel steps
     * (disk 0..6): table lookup instead of 32 lrintf/pixel.
     * The NumPy fallback quantises identically. */
    int disk_off[13][16][2];
    for (int d = 0; d < 13; d++)
        for (int k = 0; k < 16; k++) {
            disk_off[d][k][0] =
                (int)lrintf(POISSON[k][0] * d * 0.5f);
            disk_off[d][k][1] =
                (int)lrintf(POISSON[k][1] * d * 0.5f);
        }

    /* Coarse 8x8 max-pooled shadow map for lit-pixel
     * early-out: if no coarse cell within disk reach holds a
     * caster nearer than the receiver, no PCF tap can hit. */
    int cres = (res + 7) / 8;
    float coarse[128 * 128];
    if (cres > 128) cres = 128;
    for (int cyi = 0; cyi < cres; cyi++)
        for (int cxi = 0; cxi < cres; cxi++) {
            float m = 0.0f;
            for (int dy = 0; dy < 8; dy++) {
                int sy = cyi * 8 + dy;
                if (sy >= res) break;
                const float *row = smap + (size_t)sy * res;
                for (int dx = 0; dx < 8; dx++) {
                    int sx = cxi * 8 + dx;
                    if (sx >= res) break;
                    if (row[sx] > m) m = row[sx];
                }
            }
            coarse[cyi * cres + cxi] = m;
        }

    for (int y = 0; y < H; y++) {
        float row_k = (y + 0.5f - H * 0.5f) * inv_focal;
        for (int x = 0; x < W; x++) {
            size_t i = (size_t)y * W + x;
            float wgt = depth[i];
            if (wgt <= 0.0f) continue;
            float dist = 1.0f / wgt;
            float col_k = (x + 0.5f - W * 0.5f) * inv_focal;
            float wx = cx + col_k * dist;
            float wy = cy - row_k * dist;
            float wz = cam - dist;
            float rx = wx - center[0], ry = wy - center[1],
                  rz = wz - center[2];
            float su = rx * u_axis[0] + ry * u_axis[1]
                     + rz * u_axis[2];
            float sv = rx * v_axis[0] + ry * v_axis[1]
                     + rz * v_axis[2];
            if (fabsf(su) > radius || fabsf(sv) > radius)
                continue;

            /* Receiver normal from right/down neighbours;
             * depth-jump neighbours (silhouette edges) fall
             * back to up, which is exact for the ground and
             * harmless for a 1px rim. */
            float nx = 0.0f, ny = 1.0f, nz = 0.0f;
            /* Ground-plane receivers (|wy| < 0.07: asphalt,
             * pools, dashes) have an exact up normal; skip the
             * neighbour estimate for the majority receiver. */
            if (fabsf(wy) >= 0.07f && x + 1 < W && y + 1 < H) {
                float wr = depth[i + 1], wd = depth[i + W];
                if (wr > 0.0f && wd > 0.0f) {
                    float dr = 1.0f / wr, dd = 1.0f / wd;
                    float rr = dr / dist, rd = dd / dist;
                    if (rr > 0.85f && rr < 1.18f
                            && rd > 0.85f && rd < 1.18f) {
                        float t1x = cx + (col_k + 1.0f / focal) * dr
                                  - wx;
                        float t1y = cy - row_k * dr - wy;
                        float t1z = cam - dr - wz;
                        float t2x = cx + col_k * dd - wx;
                        float t2y = cy - (row_k + 1.0f / focal) * dd
                                  - wy;
                        float t2z = cam - dd - wz;
                        float gx = t1y * t2z - t1z * t2y;
                        float gy = t1z * t2x - t1x * t2z;
                        float gz = t1x * t2y - t1y * t2x;
                        float gl = sqrtf(gx * gx + gy * gy
                                         + gz * gz);
                        if (gl > 1e-12f) {
                            nx = gx / gl; ny = gy / gl;
                            nz = gz / gl;
                            if (nz < 0.0f) {
                                nx = -nx; ny = -ny; nz = -nz;
                            }
                        }
                    }
                }
            }

            /* Slope-scaled bias + normal offset: grazing
             * receivers (coat front, wall) get a large bias so
             * they do not acne; the ground keeps a small bias
             * so the shadow stays planted at the shoes. */
            float ndotl_raw = nx * w_axis[0] + ny * w_axis[1]
                            + nz * w_axis[2];
            float ndotl = ndotl_raw;
            if (ndotl < 0.0f) ndotl = 0.0f;
            if (ndotl > 1.0f) ndotl = 1.0f;
            float tan_t = sqrtf(fmaxf(1.0f - ndotl * ndotl, 0.0f))
                        / fmaxf(ndotl, 0.15f);
            if (tan_t > 2.0f) tan_t = 2.0f;
            float bias = bias_base + bias_slope * texel * tan_t;
            float off = normal_off * texel;
            /* offset point in light coords from the un-offset
             * su/sv plus the normal's light-space components */
            float pu = su + off * (nx * u_axis[0]
                                   + ny * u_axis[1]
                                   + nz * u_axis[2]);
            float pv = sv + off * (nx * v_axis[0]
                                   + ny * v_axis[1]
                                   + nz * v_axis[2]);
            float sd = rx * w_axis[0] + ry * w_axis[1]
                     + rz * w_axis[2] + off * ndotl_raw;
            float recv = sd + radius - bias;
            int ix = (int)floorf(pu * fx_scale + fx_off + 0.5f);
            int iy = (int)floorf(-pv * fx_scale + fx_off + 0.5f);

            /* Occluder-gap estimate from centre + cardinals. */
            float gap_est = 0.0f;
            static const int CARD[5][2] = {
                {0, 0}, {1, 0}, {-1, 0}, {0, 1}, {0, -1}};
            for (int k = 0; k < 5; k++) {
                int sx = ix + CARD[k][0], sy = iy + CARD[k][1];
                if (sx < 0) sx = 0; if (sx > res - 1) sx = res - 1;
                if (sy < 0) sy = 0; if (sy > res - 1) sy = res - 1;
                float caster = smap[(size_t)sy * res + sx];
                if (caster > 0.0f && caster - recv > gap_est)
                    gap_est = caster - recv;
            }
            float disk = pcf_base
                       + fminf(gap_est, 4.5f) * pcf_gap;
            if (disk > 6.0f) disk = 6.0f;
            if (gap_est <= 0.0f && res <= 1024) {
                /* Lit at centre: coarse max-pool early-out.
                 * Disk reach is pcf_base texels here. */
                int reach = (int)ceilf(disk);
                int cx0 = (ix - reach) >> 3, cx1 = (ix + reach) >> 3;
                int cy0 = (iy - reach) >> 3, cy1 = (iy + reach) >> 3;
                if (cx0 < 0) cx0 = 0;
                if (cy0 < 0) cy0 = 0;
                if (cx1 > cres - 1) cx1 = cres - 1;
                if (cy1 > cres - 1) cy1 = cres - 1;
                float cmax = 0.0f;
                for (int cyy = cy0; cyy <= cy1; cyy++)
                    for (int cxx = cx0; cxx <= cx1; cxx++) {
                        float m = coarse[cyy * cres + cxx];
                        if (m > cmax) cmax = m;
                    }
                if (cmax <= recv) continue;
            }
            int disk_q = (int)lrintf(disk * 2.0f);
            if (disk_q > 12) disk_q = 12;
            if (disk_q < 0) disk_q = 0;

            float cover = 0.0f, gap_sum = 0.0f;
            int shadowed_taps = 0;
            for (int k = 0; k < 16; k++) {
                int sx = ix + disk_off[disk_q][k][0];
                int sy = iy + disk_off[disk_q][k][1];
                if (sx < 0) sx = 0; if (sx > res - 1) sx = res - 1;
                if (sy < 0) sy = 0; if (sy > res - 1) sy = res - 1;
                float caster = smap[(size_t)sy * res + sx];
                if (caster > 0.0f && caster > recv) {
                    cover += 1.0f;
                    gap_sum += caster - recv;
                    shadowed_taps++;
                }
            }
            if (shadowed_taps == 0) continue;
            cover /= 16.0f;
            float mean_gap = gap_sum / shadowed_taps;
            /* Distance softening of strength: a caster metres
             * away throws a lighter shadow on wet asphalt
             * (ambient bounce fills it); contact stays full. */
            float att = gap_floor + (1.0f - gap_floor)
                      * expf(-mean_gap / gap_scale);
            float edge = fmaxf(fabsf(su), fabsf(sv)) / radius;
            float fade = (1.0f - edge) / 0.08f;
            if (fade > 1.0f) fade = 1.0f;
            if (fade < 0.0f) fade = 0.0f;
            float f = strength * cover * att * fade;
            if (f <= 0.001f) continue;
            unsigned char *p = img + i * 3;
            for (int c = 0; c < 3; c++) {
                float v = p[c] * (1.0f - f * tint[c]) + 0.5f;
                p[c] = (unsigned char)fminf(fmaxf(v, 0.0f),
                                             255.0f);
            }
            if (f > 0.02f) darkened++;
        }
    }
    return darkened;
}

/* ------------------------------------------ planar reflection */

static float bilinear_valid(const float *rdepth, int RW, int RH,
                            float sx, float sy) {
    int x0 = (int)floorf(sx), y0 = (int)floorf(sy);
    float fx = sx - x0, fy = sy - y0;
    float sum = 0.0f;
    for (int dy = 0; dy < 2; dy++) {
        int yy = y0 + dy;
        if (yy < 0) yy = 0; if (yy > RH - 1) yy = RH - 1;
        float wy = dy ? fy : 1.0f - fy;
        for (int dx = 0; dx < 2; dx++) {
            int xx = x0 + dx;
            if (xx < 0) xx = 0; if (xx > RW - 1) xx = RW - 1;
            float wx = dx ? fx : 1.0f - fx;
            if (rdepth[(size_t)yy * RW + xx] > 0.0f)
                sum += wx * wy;
        }
    }
    return sum;
}

static void bilinear_rgb(const unsigned char *rimg, int RW, int RH,
                         float sx, float sy, float *out) {
    int x0 = (int)floorf(sx), y0 = (int)floorf(sy);
    float fx = sx - x0, fy = sy - y0;
    out[0] = out[1] = out[2] = 0.0f;
    for (int dy = 0; dy < 2; dy++) {
        int yy = y0 + dy;
        if (yy < 0) yy = 0; if (yy > RH - 1) yy = RH - 1;
        float wy = dy ? fy : 1.0f - fy;
        for (int dx = 0; dx < 2; dx++) {
            int xx = x0 + dx;
            if (xx < 0) xx = 0; if (xx > RW - 1) xx = RW - 1;
            float w = (dx ? fx : 1.0f - fx) * wy;
            const unsigned char *p =
                rimg + ((size_t)yy * RW + xx) * 3;
            out[0] += p[0] * w; out[1] += p[1] * w;
            out[2] += p[2] * w;
        }
    }
}

/* v8: one bilinear pass returning both the valid weight and
 * the RGB sample (the v7 pair recomputed floor/clamp/weights
 * twice per tap).  Accumulation order matches bilinear_valid +
 * bilinear_rgb corner for corner, so results are identical. */
static float bilinear_tap(const unsigned char *rimg,
                          const float *rdepth, int RW, int RH,
                          float sx, float sy, float *out) {
    int x0 = (int)floorf(sx), y0 = (int)floorf(sy);
    float fx = sx - x0, fy = sy - y0;
    float valid = 0.0f;
    out[0] = out[1] = out[2] = 0.0f;
    for (int dy = 0; dy < 2; dy++) {
        int yy = y0 + dy;
        if (yy < 0) yy = 0; if (yy > RH - 1) yy = RH - 1;
        float wy = dy ? fy : 1.0f - fy;
        for (int dx = 0; dx < 2; dx++) {
            int xx = x0 + dx;
            if (xx < 0) xx = 0; if (xx > RW - 1) xx = RW - 1;
            float w = (dx ? fx : 1.0f - fx) * wy;
            size_t j = (size_t)yy * RW + xx;
            if (rdepth[j] > 0.0f)
                valid += w;
            const unsigned char *p = rimg + j * 3;
            out[0] += p[0] * w; out[1] += p[1] * w;
            out[2] += p[2] * w;
        }
    }
    return valid;
}

/* ---- v6 ripple / wetness fields: hash value-noise fBm ----
 * Mirror of ripple_wetness_fields in rendering/grade.py: same
 * tables, same uint32 hash (top 24 bits convert to float
 * exactly), same operation order, so C and NumPy agree to
 * float rounding.  Octave fields: freq_x, freq_z, cos, sin,
 * off_x, off_z, vel_x, vel_z, weight.  Anisotropic frequencies
 * (finer across depth), irrational ratios, rotated upper
 * octaves, per-octave drift: no period, no tiling, anchored
 * in world space.  Wetness octaves have zero drift (puddles
 * do not swim) and gate the ripple amplitude. */
typedef struct {
    float fx, fz, co, si, ox, oz, vx, vz, weight;
} Octave;

static const Octave RIPPLE_OCTAVES[3] = {
    {0.85f, 2.10f, 1.0f, 0.0f, 0.0f, 0.0f, 0.05f, 0.22f, 0.55f},
    {1.83f, 4.37f, 0.825336f, 0.564642f, 13.7f, 7.3f,
     -0.09f, 0.34f, 0.30f},
    {3.91f, 8.93f, 0.362358f, -0.932039f, 41.3f, 19.9f,
     0.16f, -0.52f, 0.15f}
};
static const Octave WET_OCTAVES[3] = {
    {0.42f, 0.55f, 1.0f, 0.0f, 3.1f, 9.4f, 0.0f, 0.0f, 0.55f},
    {0.91f, 1.13f, 0.825336f, 0.564642f, 17.9f, 5.2f,
     0.0f, 0.0f, 0.30f},
    {1.97f, 2.31f, 0.362358f, -0.932039f, 29.3f, 43.7f,
     0.0f, 0.0f, 0.15f}
};

static float hash_value(int ix, int iz, uint32_t seed_mix) {
    uint32_t h = (uint32_t)ix * 374761393u
               + (uint32_t)iz * 668265263u + seed_mix;
    h = (h ^ (h >> 13)) * 1274126177u;
    h ^= h >> 16;
    return (float)(h >> 8) * (2.0f / 16777216.0f) - 1.0f;
}

static float value_noise(float x, float z, int seed) {
    uint32_t seed_mix = (uint32_t)seed * 2246822519u;
    float floor_x = floorf(x), floor_z = floorf(z);
    int ix = (int)floor_x, iz = (int)floor_z;
    float fx = x - floor_x, fz = z - floor_z;
    float ux = fx * fx * fx * (fx * (fx * 6.0f - 15.0f) + 10.0f);
    float uz = fz * fz * fz * (fz * (fz * 6.0f - 15.0f) + 10.0f);
    float a = hash_value(ix, iz, seed_mix);
    float b = hash_value(ix + 1, iz, seed_mix);
    float c = hash_value(ix, iz + 1, seed_mix);
    float d = hash_value(ix + 1, iz + 1, seed_mix);
    float top = a + (b - a) * ux;
    float bot = c + (d - c) * ux;
    return top + (bot - top) * uz;
}

static float fbm(float wx, float wz, const Octave *octaves,
                 int seed, float time) {
    float total = 0.0f;
    for (int i = 0; i < 3; i++) {
        const Octave *o = &octaves[i];
        float px = wx * o->fx + o->ox + time * (o->vx * o->fx);
        float pz = wz * o->fz + o->oz + time * (o->vz * o->fz);
        total += o->weight * value_noise(px * o->co - pz * o->si,
                                         px * o->si + pz * o->co,
                                         seed + 101 * i);
    }
    return total;
}

/* (dx, dy, wet01): displacement in distortion units, wetness
 * in [0,1]; scales match grade.py (dx distribution matched to
 * the v5 sine ripple, dy independent instead of 0.33*dx).
 * v8: split into wetness / ripple halves so the composite can
 * early-out on dry/far pixels before paying for the two
 * ripple fBm fields (24 of the 36 hash evaluations). */
static float wet01_field(float wx, float wz) {
    float wet = 0.53f + 1.5f * fbm(wx, wz, WET_OCTAVES, 3911, 0.0f);
    if (wet > 1.0f) wet = 1.0f;
    if (wet < 0.0f) wet = 0.0f;
    return wet;
}

static void ripple_fields(float wx, float wz, float time,
                          float wet01, float *dx, float *dy) {
    float gain = 0.70f + 0.45f * wet01;
    *dx = 2.8f * gain * fbm(wx, wz, RIPPLE_OCTAVES, 11, time);
    *dy = 1.0f * gain * fbm(wx, wz, RIPPLE_OCTAVES, 733, time);
}

/* img (H,W,3) uint8 in/out; depth (H,W) float32; rimg/rdepth
 * the mirrored-scene render at (RH,RW), sampled bilinearly at
 * native resolution (v4 upscaled it to full frame first).
 * params:
 *   [0] focal [1] center_x [2] center_y [3] cam_dist
 *   [4] time [5] strength [6] ground_y [7] ground_tol
 *   [8] distortion [9] wet_base [10] wet_noise [11] wet_hero
 *   [12] alpha_cap [13] fresnel_base [14] fresnel_exp
 *   [15] fade_start [16] fade_rate [17] highlight
 *   [18..21] smear offsets [22..25] smear weights
 * Returns number of ground pixels composited. */
int xsx_planar_reflection(unsigned char *img, const float *depth,
                          int W, int H,
                          const unsigned char *rimg,
                          const float *rdepth, int RW, int RH,
                          const float *params) {
    const float focal = params[0], cx = params[1], cy = params[2];
    const float cam = params[3], time = params[4];
    const float strength = params[5], ground_y = params[6];
    const float ground_tol = params[7], distortion = params[8];
    const float wet_base = params[9], wet_noise = params[10];
    const float wet_hero = params[11], alpha_cap = params[12];
    const float fres_base = params[13], fres_exp = params[14];
    const float fade_start = params[15], fade_rate = params[16];
    const float highlight = params[17];
    const float px_scale = W / 1080.0f;
    const float inv_focal = 1.0f / focal;
    const float scale_x = (float)RW / W;
    const float scale_y = (float)RH / H;
    const float smear_h = H / 1920.0f;
    /* v9: smear taps from params (sharper core than v8) */
    const float smear[4] = {params[18] * smear_h,
                            params[19] * smear_h,
                            params[20] * smear_h,
                            params[21] * smear_h};
    const float weights[4] = {params[22], params[23],
                              params[24], params[25]};
    const float cool[3] = {0.88f, 0.94f, 1.02f};
    /* v8: fresnel pow(x, fres_exp) via a 1024-entry LUT with
     * linear interpolation (error <1e-6 in alpha; powf per
     * ground pixel was a measurable slice of the composite).
     * Rebuilt per call so any exponent stays correct. */
    float fres_lut[1025];
    for (int i = 0; i <= 1024; i++)
        fres_lut[i] = powf(i / 1024.0f, fres_exp);
    int composited = 0;

    for (int y = 0; y < H; y++) {
        float row_k = (y + 0.5f - H * 0.5f) * inv_focal;
        for (int x = 0; x < W; x++) {
            size_t i = (size_t)y * W + x;
            float wgt = depth[i];
            if (wgt <= 0.0f) continue;
            float dist = 1.0f / wgt;
            float wy = cy - row_k * dist;
            if (fabsf(wy - ground_y) >= ground_tol) continue;
            float col_k = (x + 0.5f - W * 0.5f) * inv_focal;
            float wx = cx + col_k * dist;
            float wz = cam - dist;

            /* v8 order: wetness + fresnel/fade first.  Their
             * product caps alpha (w_sum <= 1), so dry/far
             * pixels skip both ripple fBm fields and the
             * 4-tap sampling entirely.  Threshold 0.003 alpha
             * moves a pixel by <0.8 of one level. */
            float wet01 = wet01_field(wx, wz);
            float vy = wy - cy;
            float vlen = sqrtf((wx - cx) * (wx - cx) + vy * vy
                               + (wz - cam) * (wz - cam));
            float cos_i = fabsf(vy) / fmaxf(vlen, 1e-6f);
            float fres_x = 1.0f - cos_i;
            if (fres_x < 0.0f) fres_x = 0.0f;
            if (fres_x > 1.0f) fres_x = 1.0f;
            float fres_pos = fres_x * 1024.0f;
            int fres_i = (int)fres_pos;
            if (fres_i > 1023) fres_i = 1023;
            float fres_pow = fres_lut[fres_i]
                + (fres_lut[fres_i + 1] - fres_lut[fres_i])
                * (fres_pos - fres_i);
            float fresnel = fres_base + (1.0f - fres_base)
                          * fres_pow;
            float hero_q = (wx / 1.9f) * (wx / 1.9f)
                + ((wz - 0.4f) / 2.6f) * ((wz - 0.4f) / 2.6f);
            float hero = hero_q > 10.0f ? 0.0f : expf(-hero_q);
            float wet = wet_base + wet_noise * wet01
                      + wet_hero * hero;
            if (wet > 1.0f) wet = 1.0f;
            if (wet < 0.0f) wet = 0.0f;
            float fade = dist <= fade_start ? 1.0f
                : expf(-(dist - fade_start) * fade_rate);
            float alpha_max = strength * fresnel * wet * fade;
            if (alpha_max <= 0.003f) continue;

            /* v6 ripple: value-noise fBm anchored in world
             * space, wetness-gated (see fields above). */
            float dx_f, dy_f;
            ripple_fields(wx, wz, time, wet01, &dx_f, &dy_f);
            float dx = distortion * px_scale * dx_f;
            float dy = distortion * px_scale * dy_f;

            float sx = (x + dx + 0.5f) * scale_x - 0.5f;
            float col_sum[3] = {0.0f, 0.0f, 0.0f};
            float w_sum = 0.0f;
            for (int k = 0; k < 4; k++) {
                float sy = (y + dy + smear[k] + 0.5f) * scale_y
                         - 0.5f;
                float rgb[3];
                float m = bilinear_tap(rimg, rdepth, RW, RH,
                                       sx, sy, rgb)
                        * weights[k];
                if (m <= 0.0f) continue;
                col_sum[0] += rgb[0] * m;
                col_sum[1] += rgb[1] * m;
                col_sum[2] += rgb[2] * m;
                w_sum += m;
            }
            if (w_sum <= 0.001f) continue;
            float inv_w = 1.0f / w_sum;
            float refl[3];
            for (int c = 0; c < 3; c++)
                refl[c] = col_sum[c] * inv_w * cool[c];
            if (highlight != 0.0f) {
                /* v9 highlight-selective gain, mirroring
                 * grade.py: bright reflections pop, dark
                 * ones barely move */
                float lum = (refl[0] * 0.299f
                             + refl[1] * 0.587f
                             + refl[2] * 0.114f) / 255.0f;
                float gain = 1.0f + highlight * lum * lum;
                for (int c = 0; c < 3; c++)
                    refl[c] *= gain;
            }

            float alpha = alpha_max * w_sum;
            if (alpha > alpha_cap) alpha = alpha_cap;
            if (alpha <= 0.001f) continue;
            unsigned char *p = img + i * 3;
            for (int c = 0; c < 3; c++) {
                float v = refl[c] * alpha
                        + p[c] * (1.0f - alpha) + 0.5f;
                p[c] = (unsigned char)fminf(fmaxf(v, 0.0f),
                                             255.0f);
            }
            composited++;
        }
    }
    return composited;
}
