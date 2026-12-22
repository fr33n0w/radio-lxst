"""Kaleidoscope on the graphics card: mirrored patterns that turn with the music."""
NAME = "Kaleidoscope"
KIND = "vis"
ABOUT = ("Mirrored colour patterns, drawn by the graphics card (needs OpenGL). The bass pushes them, "
         "the bands light the rings, the kicks flash.")
PARAMS = {"mirrors": (3, 16, 8, ""), "speed": (0.1, 3.0, 1.0, "x"), "zoom": (0.5, 3.0, 1.5, "x")}

# GLSL, Shadertoy style: write mainImage. Given: iResolution, iTime, uLevel, uBass, uBeat (0..1),
# band(i) 0..1 for i 0..31 (low to high), wave(x) -1..1 for x 0..1, and every PARAMS key as p_KEY.
SHADER = """
mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }

void mainImage(out vec4 o, in vec2 fc) {
    vec2 uv = (fc - 0.5 * iResolution.xy) / iResolution.y;
    float t = iTime * 0.25 * p_speed;
    float r = length(uv);
    float a = atan(uv.y, uv.x) + t * 0.5;
    float seg = 6.2831853 / floor(p_mirrors);
    a = mod(a, seg);
    a = abs(a - seg * 0.5);
    vec2 p = r * vec2(cos(a), sin(a)) * (p_zoom + uBass * 0.6);
    vec3 col = vec3(0.0);
    for (int i = 0; i < 5; i++) {
        p = abs(fract(p + vec2(t * 0.3, -t * 0.2)) - 0.5) * 1.7;
        p *= rot(t + float(i) * 0.7);
        float d = length(p);
        col += (0.5 + 0.5 * cos(6.2831853 * (d + vec3(0.0, 0.33, 0.67) + t * 0.4 + float(i) * 0.12)))
               * smoothstep(0.6, 0.0, abs(d - 0.35));
    }
    col /= 3.0;
    col *= 0.5 + 1.2 * band(int(r * 40.0));
    col += uBeat * 0.2 * vec3(1.0, 0.8, 0.6);
    col *= smoothstep(1.3, 0.3, r);
    o = vec4(pow(col, vec3(0.9)), 1.0);
}
"""
