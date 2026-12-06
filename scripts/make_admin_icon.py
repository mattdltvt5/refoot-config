"""Rebuild the grey ReFoot Admin icons from vector-quality sources: the app's
1024px mark (geometry, refoot_flutter/assets/icon/app_icon.png) recoloured with
the admin palette, plus a solid wrench from the admin's own UIcons font, drawn at
2048px and only ever downscaled. refoot-admin-icon-source.png (181px) is used to
SAMPLE colours only, never output.

Writes refoot-admin-icon-32/180/192/512/1024.png (full-bleed: favicon, Apple touch,
manifest "any") and refoot-admin-maskable-192/1024.png (manifest "maskable":
launcher icon + Android launch splash, design inside the 80% safe zone).

Run from refoot-config with refoot_flutter checked out alongside:
    python scripts/make_admin_icon.py [preview_dir]
preview_dir, if given, gets comparison images (old vs new, circle-cropped)."""
import sys
from statistics import median
from PIL import Image, ImageDraw, ImageFont, ImageChops, ImageFilter

out_dir = sys.argv[1] if len(sys.argv) > 1 else None
N = 2048   # work size; outputs are downscaled (max 512px), so every edge is antialiased
app = Image.open('../refoot_flutter/assets/icon/app_icon.png').convert('RGB').resize((N, N), Image.BICUBIC)
admin_small = Image.open('refoot-admin-icon-source.png').convert('RGB')
admin = admin_small.resize((N, N), Image.BICUBIC)   # only to SAMPLE colours, never output

# 1. Colour regions of the app mark.
K = 10
q = app.quantize(colors=K, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
idx = q.load()
apx = admin.load()

# Wrench area (top-left quadrant) and the rounded corners are excluded from sampling.
def excluded(x, y):
    if 0.08 * N < x < 0.44 * N and 0.04 * N < y < 0.33 * N:
        return True
    r = 0.13 * N
    for cx, cy in ((r, r), (N - r, r), (r, N - r), (N - r, N - r)):
        if (x < r or x > N - r) and (y < r or y > N - r) and (x - cx) ** 2 + (y - cy) ** 2 > (r * 0.9) ** 2:
            return True
    return False

samples = {i: [] for i in range(K)}
for y in range(0, N, 8):
    for x in range(0, N, 8):
        if not excluded(x, y):
            samples[idx[x, y]].append(apx[x, y])
mapping = {}
for i, px in samples.items():
    if px:
        mapping[i] = tuple(int(median(c[k] for c in px)) for k in range(3))
    else:
        mapping[i] = (60, 70, 75)
pal = []
for i in range(256):
    pal += list(mapping.get(i, (0, 0, 0)))
q.putpalette(pal)
icon = q.convert('RGB').filter(ImageFilter.ModeFilter(9))   # drop 1-2px stray edge pixels

# 2. Solid wrench (UIcons fi-br-wrench-alt, outline filled in), in the light top-left quadrant.
font = ImageFont.truetype('uicons/webfonts/uicons-bold-rounded.woff', int(0.34 * N))
glyph = Image.new('L', (N, N), 0)
ImageDraw.Draw(glyph).text((0, 0), chr(0xF639), font=font, fill=255)
glyph = glyph.crop(glyph.getbbox())
# Fill the outline's inside: flood the outside, everything else is the wrench.
w, h = glyph.size
pad = Image.new('L', (w + 2, h + 2), 0)
pad.paste(glyph, (1, 1))
ImageDraw.floodfill(pad, (0, 0), 128, thresh=60)
solid = pad.point(lambda v: 0 if v == 128 else 255).crop((1, 1, w + 1, h + 1))
target = int(0.31 * N)
solid = solid.resize((target, int(target * h / w)), Image.LANCZOS)
dark = mapping[idx[int(0.8 * N), int(0.15 * N)]]          # the dark top-right quadrant's colour
# As in the original: big, head near the quadrant's top-right, handle running into
# the band, clipped to the light top-left quadrant.
x0 = int(0.055 * N)
y0 = int(0.055 * N)
layer = Image.new('L', (N, N), 0)
layer.paste(solid, (x0, y0))
quad = Image.new('L', (N, N), 0)
band_top = next(y for y in range(N) if idx[int(0.25 * N), y] != idx[int(0.25 * N), int(0.1 * N)])
ImageDraw.Draw(quad).rectangle((0, 0, N // 2 - 1, band_top - 1), fill=255)
icon.paste(Image.new('RGB', (N, N), dark), (0, 0), ImageChops.multiply(layer, quad))

for n, name in ((1024, 'refoot-admin-icon-1024.png'), (512, 'refoot-admin-icon-512.png'), (192, 'refoot-admin-icon-192.png'),
                (180, 'refoot-admin-icon-180.png'), (32, 'refoot-admin-icon-32.png')):
    icon.resize((n, n), Image.LANCZOS).save(name, optimize=True)
# 3. Maskable variant: launchers / the splash crop the icon to a circle or squircle
#    and only the centre 80% is guaranteed visible. Shrink the design to 66% and
#    extend each quadrant's edge colour outward, so nothing important is cut.
S = 0.66
m = int(N * S)
inner = icon.resize((m, m), Image.LANCZOS)
p0 = (N - m) // 2
p1 = N - m - p0
mask_icon = Image.new('RGB', (N, N))
mask_icon.paste(inner, (p0, p0))
# edges: stretch the outermost row / column (stray antialiasing pixels removed
# first, or each would become a line); corners: the corner pixel
edge = lambda strip: strip.filter(ImageFilter.ModeFilter(15))
mask_icon.paste(edge(inner.crop((0, 0, m, 1))).resize((m, p0)), (p0, 0))
mask_icon.paste(edge(inner.crop((0, m - 1, m, m))).resize((m, p1)), (p0, p0 + m))
mask_icon.paste(edge(inner.crop((0, 0, 1, m))).resize((p0, m)), (0, p0))
mask_icon.paste(edge(inner.crop((m - 1, 0, m, m))).resize((p1, m)), (p0 + m, p0))
for (cx, cy, box) in ((0, 0, (0, 0, p0, p0)), (m - 1, 0, (p0 + m, 0, N, p0)),
                      (0, m - 1, (0, p0 + m, p0, N)), (m - 1, m - 1, (p0 + m, p0 + m, N, N))):
    mask_icon.paste(inner.getpixel((cx, cy)), box)
# The centre circle runs off the design's bottom edge; stretching it would draw
# stripes, so continue the ring itself into the extra space below.
ring_c = icon.getpixel((N // 2, N - 1 - int(0.3 * N)))   # the ring / stem colour (stem)
def runs(y):
    # x where the ring starts / the inner disc starts on row y (left half)
    row = [icon.getpixel((x, y)) for x in range(N // 2)]
    near = lambda a, b: sum(abs(a[k] - b[k]) for k in range(3)) < 40
    xo = next(x for x in range(N // 2) if near(row[x], ring_c))
    xi = next(x for x in range(xo, N // 2) if not near(row[x], ring_c))
    return N / 2 - xo, N / 2 - xi
ya, yb = int(0.93 * N), N - 1
(oa, ia), (ob, ib) = runs(ya), runs(yb)
# half-width h(y)^2 = R^2 - (y - cy)^2  ->  solve cy from two rows (outer edge)
cy = (oa ** 2 - ob ** 2 + ya ** 2 - yb ** 2) / (2 * (ya - yb))
R_out = (ob ** 2 + (yb - cy) ** 2) ** 0.5
R_in = (ib ** 2 + (yb - cy) ** 2) ** 0.5
print('ring', round(cy / N, 3), round(R_out / N, 3), round(R_in / N, 3))
bl = mask_icon.getpixel((4, p0 + m - 1)); br = mask_icon.getpixel((N - 5, p0 + m - 1))   # match the side padding
bottom = Image.new('RGB', (N, N), bl)
bottom.paste(br, (N // 2, 0, N, N))
d = ImageDraw.Draw(bottom)
X = lambda v: p0 + v * S
cx = X(N / 2); cyy = X(cy); ro = R_out * S; ri = R_in * S
d.ellipse((cx - ro, cyy - ro, cx + ro, cyy + ro), fill=ring_c)
d.pieslice((cx - ri, cyy - ri, cx + ri, cyy + ri), 90, 270, fill=bl)
d.pieslice((cx - ri, cyy - ri, cx + ri, cyy + ri), -90, 90, fill=br)
mask_icon.paste(bottom.crop((0, p0 + m, N, N)), (0, p0 + m))
# No 512 maskable: Chrome picks the splash icon as the smallest maskable >= 128dp x DPR
# (<= 512px) and then shows only its centre 2/3 (adaptive crop), so a 512 would be
# upscaled; with only 192 + 1024 on offer it takes the 1024.
for n in (1024, 192):
    mask_icon.resize((n, n), Image.LANCZOS).save(f'refoot-admin-maskable-{n}.png', optimize=True)
prev = mask_icon.resize((512, 512), Image.LANCZOS)
circ = Image.new('L', (512, 512), 0)
ImageDraw.Draw(circ).ellipse((0, 0, 511, 511), fill=255)
safe = prev.copy(); ImageDraw.Draw(safe).ellipse((51, 51, 460, 460), outline=(255, 0, 0), width=2)
mcmp = Image.new('RGB', (1560, 520), 'white')
mcmp.paste(icon.resize((512, 512), Image.LANCZOS), (0, 4), circ)   # old: full-bleed, circle-cropped
mcmp.paste(prev, (524, 4), circ)                                    # new maskable, circle-cropped
mcmp.paste(safe, (1048, 4))                                         # new, with the 80% safe zone
if out_dir:
    mcmp.save(f'{out_dir}/admin_maskable_cmp.png')
cmp = Image.new('RGB', (1040, 520), 'white')
cmp.paste(admin_small.resize((512, 512), Image.NEAREST), (0, 4))
cmp.paste(icon.resize((512, 512), Image.LANCZOS), (524, 4))
if out_dir:
    cmp.save(f'{out_dir}/admin_icon_cmp.png')
print('wrote refoot-admin-icon-32/180/192/512/1024.png, refoot-admin-maskable-192/1024.png')
