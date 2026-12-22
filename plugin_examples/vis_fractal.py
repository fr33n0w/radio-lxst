"""Fractal on the graphics card: a Julia set that breathes with the music."""
NAME = "Fractal"
KIND = "vis"
ABOUT = ("A Julia fractal drawn by the graphics card (needs OpenGL). Its shape drifts slowly, the bass "
         "zooms in, the bands colour the edges, the kicks flash.")
PARAMS = {"speed": (0.1, 3.0, 1.0, "x"), "detail": (32, 256, 128, "steps"), "palette": ["fire", "ocean", "rainbow"]}

# GLSL, Shadertoy style: see vis_kaleido.py for what is given.
SHADER = """
vec3 palette(float k) {
    if (p_palette < 0.5) return vec3(1.6 * k, 1.2 * k * k, 0.6 * k * k * k) * 1.4;
    if (p_palette < 1.5) return vec3(0.2 * k, 0.6 * k, 0.4 + 0.6 * k) * 1.3;
    return 0.5 + 0.5 * cos(6.2831853 * (k * 2.0 + vec3(0.0, 0.33, 0.67)));
}

void mainImage(out vec4 o, in vec2 fc) {
    vec2 uv = (fc - 0.5 * iResolution.xy) / iResolution.y;
    float t = iTime * 0.12 * p_speed;
    vec2 z = uv * (2.4 - 0.5 * uBass);
    vec2 c = vec2(-0.745 + 0.08 * cos(t), 0.15 + 0.08 * sin(t * 1.3));
    int steps = int(p_detail);
    float n = 0.0;
    for (int i = 0; i < 256; i++) {
        if (i >= steps) break;
        z = vec2(z.x * z.x - z.y * z.y, 2.0 * z.x * z.y) + c;
        if (dot(z, z) > 256.0) break;
        n += 1.0;
    }
    if (n >= float(steps)) { o = vec4(0.0, 0.0, 0.0, 1.0); return; }
    float k = clamp((n - log2(log2(dot(z, z))) + 4.0) / float(steps) * 3.0, 0.0, 1.0);
    vec3 col = palette(fract(k + iTime * 0.03));
    col *= 0.6 + 0.8 * band(int(k * 31.0));
    col += uBeat * 0.15;
    o = vec4(col, 1.0);
}
"""
