"""Draw the Texas flag in the two emoji styles the page shows it beside.

Only WhatsApp has a Texas flag emoji, so the page draws one, matched to whichever flags the
browser shows (app.mjs picks): Apple Color Emoji on Apple devices, which the page's font list
tries first, and Noto Color Emoji everywhere else, from the bundled static/flags.woff2.

- Noto: built from Noto's own colour glyph for Chile, which has Texas's layout (white over red,
  blue on the hoist side, a white star). Its wave, outline and shading are kept; the canton
  becomes Texas's full-height band (both are a third of the flag's length) and the star moves
  to the band's centre at Texas's size. Noto composites its shading with a soft-light blend;
  that blend is computed here into plain gradient fills, so the SVG needs no CSS.
- Apple: Apple's artwork isn't public, so this is an original drawing matched to measurements
  of how Apple Color Emoji draws flags on macOS (Core Text, Chile at 400 px): the same box, the
  same S-shaped wave (a cubic fitted to its top edge within half a pixel), rounded corners, and
  its lighting, as a multiply profile across the flag plus a soft inner edge shadow.

Texas law gives its flag the US flag's colours, so each style uses its emoji set's US colours.
Texas Government Code 3100.002 sets the layout: 2:3, a blue band a third of the length, equal
white and red stripes, and a star whose points touch a circle three quarters of the band wide.

    uv run --no-project --with fonttools --with brotli python attacks/build_flags.py

Prints the CSS each image needs to sit exactly where its emoji style puts a flag glyph.
"""

from math import cos, pi, sin, sqrt
from pathlib import Path
import re

from fontTools.pens.basePen import decomposeQuadraticSegment
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont


STATIC = Path(__file__).with_name("static")
STAR_TIPS = 5


def star(cx, cy, radius, place=lambda x, y: (x, y)):
    """A five-pointed star, one point up, its points on a circle of `radius`."""
    inner = radius * sin(pi / 10) / sin(3 * pi / 10)
    points = []
    for k in range(2 * STAR_TIPS):
        angle = -pi / 2 + k * pi / STAR_TIPS
        r = radius if k % 2 == 0 else inner
        points.append(place(cx + r * cos(angle), cy + r * sin(angle)))
    return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in points) + "Z"


def hex_color(rgb):
    return "#" + "".join(f"{max(0, min(255, round(c * 255))):02x}" for c in rgb)


def rgb(value):
    return tuple(int(value[i:i + 2], 16) / 255 for i in (1, 3, 5))


def gradient(name, x1, y1, x2, y2, stops):
    rows = "".join(f'<stop offset="{offset:.3f}" stop-color="{color}"/>' for offset, color in stops)
    return f'<linearGradient id="{name}" gradientUnits="userSpaceOnUse" x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}">{rows}</linearGradient>'


# Noto ---------------------------------------------------------------------------------------

def soft_light(backdrop, source):
    """The W3C soft-light blend of one channel, both in 0..1."""
    if source <= .5:
        return backdrop - (1 - 2 * source) * backdrop * (1 - backdrop)
    d = ((16 * backdrop - 12) * backdrop + 4) * backdrop if backdrop <= .25 else sqrt(backdrop)
    return backdrop + (2 * source - 1) * (d - backdrop)


def ligature(font, text):
    """The glyph GSUB substitutes for a character sequence, such as a flag's two letters."""
    cmap = font.getBestCmap()
    names = [cmap[ord(character)] for character in text]
    for lookup in font["GSUB"].table.LookupList.Lookup:
        for table in lookup.SubTable:
            table = getattr(table, "ExtSubTable", table)
            for ligature in getattr(table, "ligatures", {}).get(names[0], []):
                if ligature.Component == names[1:]:
                    return ligature.LigGlyph
    raise ValueError(f"No ligature for {text!r}")


def edge_heights(glyphs, layer, x):
    """Where a painted glyph's outline crosses the vertical line at `x`."""
    transform = (1, 0, 0, 1, 0, 0)
    if layer.Format in (12, 13):
        t = layer.Transform
        transform, layer = (t.xx, t.yx, t.xy, t.yy, t.dx, t.dy), layer.Paint
    recording = RecordingPen()
    glyphs[layer.Glyph].draw(TransformPen(recording, transform))
    points, start = [], None
    for operator, arguments in recording.value:
        if operator == "moveTo":
            start = arguments[0]
            points.append([start])
        elif operator == "lineTo":
            points[-1].append(arguments[0])
        elif operator == "qCurveTo":
            previous = points[-1][-1]
            for control, end in decomposeQuadraticSegment(arguments):
                for i in range(1, 9):
                    t = i / 8
                    points[-1].append(tuple((1 - t) ** 2 * p + 2 * t * (1 - t) * c + t * t * e
                                            for p, c, e in zip(previous, control, end)))
                previous = end
        elif operator == "closePath":
            points[-1].append(start)
    for contour in points:
        for (x0, y0), (x1, y1) in zip(contour, contour[1:]):
            if x0 != x1 and min(x0, x1) <= x <= max(x0, x1):
                yield y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def noto():
    font = TTFont(STATIC / "flags.woff2")
    glyphs, colr, palette = font.getGlyphSet(), font["COLR"].table, font["CPAL"].palettes[0]
    name = ligature(font, "\U0001f1e8\U0001f1f1")
    paint = next(record.Paint for record in colr.BaseGlyphList.BaseGlyphPaintRecord if record.BaseGlyph == name)
    # Chile: soft-light(source: gradient masked to the flag, backdrop: the flag's layers).
    assert paint.Format == 32 and int(paint.CompositeMode) == 20
    shade = paint.SourcePaint.SourcePaint
    layers = [colr.LayerList.Paint[i] for i in range(paint.BackdropPaint.FirstLayerIndex,
                                                      paint.BackdropPaint.FirstLayerIndex + paint.BackdropPaint.NumLayers)]

    def outline(layer):
        transform = (1, 0, 0, 1, 0, 0)
        if layer.Format in (12, 13):
            t = layer.Transform
            transform, layer = (t.xx, t.yx, t.xy, t.yy, t.dx, t.dy), layer.Paint
        pen, bounds = SVGPathPen(glyphs), BoundsPen(glyphs)
        glyphs[layer.Glyph].draw(TransformPen(pen, transform))
        glyphs[layer.Glyph].draw(TransformPen(bounds, transform))
        color = palette[layer.Paint.PaletteIndex]
        return pen.getCommands(), bounds.bounds, f"#{color.red:02x}{color.green:02x}{color.blue:02x}", layer.Paint.Alpha * color.alpha / 255

    flag, white, canton, *rest = [outline(layer) for layer in layers]
    *star_pieces, border = rest
    assert (flag[2], white[2], canton[2], border[2]) == ("#d52b1e", "#ffffff", "#0039a6", "#1a1a1a")
    # The canton's right edge is the band's: both are a third of the flag's length.
    band_right = canton[1][2]
    xmin, ymin, xmax, ymax = flag[1]
    # Each of the star's ten pieces starts at one of its five points.
    tips = [tuple(map(float, re.match(r"M\s*(-?[\d.]+)[ ,]+(-?[\d.]+)", piece[0]).groups())) for piece in star_pieces]
    cx, cy = sum(x for x, _ in tips) / len(tips), sum(y for _, y in tips) / len(tips)
    chile_radius = sum(sqrt((x - cx) ** 2 + (y - cy) ** 2) for x, y in tips) / len(tips)
    # Texas's star sits half way down the band, where the flag's wave puts that at this x.
    crossings = sorted(y for y in edge_heights(glyphs, layers[0], cx))
    middle = (crossings[0] + crossings[-1]) / 2
    texas_radius = .375 * (band_right - xmin)
    scale = texas_radius / chile_radius
    star_transform = f"translate({cx:.2f} {middle:.2f}) scale({scale:.4f}) translate({-cx:.2f} {-cy:.2f})"

    # The shading line, with COLRv1's rotation point folded in (p1 projected perpendicular to p0→p2).
    p0, p1, p2 = (shade.x0, shade.y0), (shade.x1, shade.y1), (shade.x2, shade.y2)
    normal = (p2[1] - p0[1], -(p2[0] - p0[0]))
    along = (p1[0] - p0[0], p1[1] - p0[1])
    k = (along[0] * normal[0] + along[1] * normal[1]) / (normal[0] ** 2 + normal[1] ** 2)
    end = (p0[0] + k * normal[0], p0[1] + k * normal[1])
    stops = [(s.StopOffset, palette[s.PaletteIndex], s.Alpha) for s in shade.ColorLine.ColorStop]

    def shaded(color):
        """Noto's shading soft-lit over one colour, sampled finely enough to follow its curve."""
        result = []
        for i in range(17):
            t = i / 16
            for (o0, c0, a0), (o1, c1, a1) in zip(stops, stops[1:]):
                if o0 <= t <= o1:
                    f = (t - o0) / (o1 - o0)
                    gray = ((1 - f) * c0.red + f * c1.red) / 255
                    alpha = ((1 - f) * a0 * c0.alpha + f * a1 * c1.alpha) / 255
                    break
            result.append((t, hex_color([(1 - alpha) * b + alpha * soft_light(b, gray) for b in rgb(color)])))
        return result
    us_red, us_blue = "#b22234", "#3c3b6e"
    defs = "".join(gradient(f"n-{key}", p0[0], p0[1], end[0], end[1], shaded(color))
                   for key, color in (("red", us_red), ("blue", us_blue)))
    width, height = xmax - xmin, ymax - ymin
    body = (f'<clipPath id="n-band"><rect x="{xmin - 1:.0f}" y="{ymin - 1:.0f}" width="{band_right - xmin + 1:.2f}" height="{height + 2:.0f}"/></clipPath>'
            f'<g transform="scale(1 -1)">'
            f'<path fill="url(#n-red)" d="{flag[0]}"/>'
            f'<path fill="#fff" d="{white[0]}"/>'
            f'<path fill="url(#n-blue)" clip-path="url(#n-band)" d="{flag[0]}"/>'
            f'<g fill="#fff" transform="{star_transform}">' + "".join(f'<path d="{piece[0]}"/>' for piece in star_pieces) + "</g>"
            f'<path fill="#1a1a1a" fill-opacity="{border[3]:.2f}" d="{border[0]}"/></g>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{xmin:.0f} {-ymax:.0f} {width:.0f} {height:.0f}" '
           f'width="{width:.0f}" height="{height:.0f}"><title>Texas</title><defs>{defs}</defs>{body}</svg>\n')
    (STATIC / "flag-us-tx-noto.svg").write_text(svg, encoding="utf-8")
    em, advance = font["head"].unitsPerEm, font["hmtx"][name][0]
    return {"width": width / em, "height": height / em, "left": xmin / em, "right": (advance - xmax) / em, "baseline": ymin / em}


# Apple --------------------------------------------------------------------------------------

# Measured at 400 px (an em of 400): the ink box, the flag's straight ends, the top edge as a
# cubic in t = (x - LEFT) / (RIGHT - LEFT), and the height, which grows slightly to the right.
APPLE_EM, APPLE_BOX, APPLE_BASELINE = 400, (22, 22, 355, 257), -22  # left, right margin, size; ink bottom above baseline
LEFT, RIGHT = 1.76, 353.97
TOP = (21.18, 62.65, -28.64, 14.83)
HEIGHT = (222.7, 227.2)
CORNER = 7
# Lighting across the flag (fraction of length, brightness), from its white and red stripes.
LIGHT = ((0, .70), (.03, .80), (.08, .85), (.18, .89), (.3, .94), (.42, .99), (.5, 1), (.62, 1), (.7, .94),
         (.78, .86), (.86, .77), (.9, .75), (.94, .81), (.97, .8), (1, .72))
APPLE_RED, APPLE_BLUE = "#e23749", "#145aa5"


def bezier(points, t):
    return sum(p * c for p, c in zip(points, ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)))


def top(x):
    return bezier(TOP, (x - LEFT) / (RIGHT - LEFT))


def depth(x):
    return HEIGHT[0] + (HEIGHT[1] - HEIGHT[0]) * (x - LEFT) / (RIGHT - LEFT)


def edge(v, start=LEFT, end=RIGHT, steps=24):
    """A smooth path along the line `v` of the way down the flag, as short cubic pieces."""
    xs = [start + (end - start) * i / steps for i in range(steps + 1)]
    y = lambda x: top(x) + v * depth(x)
    slope = lambda x: (y(x + .01) - y(x - .01)) / .02
    parts = []
    for a, b in zip(xs, xs[1:]):
        third = (b - a) / 3
        parts.append(f"C{a + third:.2f} {y(a) + slope(a) * third:.2f} {b - third:.2f} {y(b) - slope(b) * third:.2f} {b:.2f} {y(b):.2f}")
    return f"{xs[0]:.2f} {y(xs[0]):.2f}", "".join(parts)


def apple():
    r = CORNER
    start, upper = edge(0, LEFT + r, RIGHT - r)
    _, lower = edge(1, RIGHT - r, LEFT + r)
    outline = (f"M{LEFT:.2f} {top(LEFT) + r:.2f}Q{LEFT:.2f} {top(LEFT):.2f} {start}{upper}"
               f"Q{RIGHT:.2f} {top(RIGHT):.2f} {RIGHT:.2f} {top(RIGHT) + r:.2f}"
               f"L{RIGHT:.2f} {top(RIGHT) + depth(RIGHT) - r:.2f}"
               f"Q{RIGHT:.2f} {top(RIGHT) + depth(RIGHT):.2f} {RIGHT - r:.2f} {top(RIGHT - r) + depth(RIGHT - r):.2f}{lower}"
               f"Q{LEFT:.2f} {top(LEFT) + depth(LEFT):.2f} {LEFT:.2f} {top(LEFT) + depth(LEFT) - r:.2f}Z")
    first, middle = edge(.5, LEFT, RIGHT)
    _, back = edge(0, RIGHT, LEFT)
    white = f"M{first}{middle}L{RIGHT:.2f} {top(RIGHT):.2f}{back}Z"
    band = LEFT + (RIGHT - LEFT) / 3
    cx = (LEFT + band) / 2

    def place(x, y):
        # Follow the wave: keep each point's height relative to the centre line where it lands.
        return x, top(x) + depth(x) / 2 + (y - (top(cx) + depth(cx) / 2)) * depth(x) / depth(cx)
    texas_star = star(cx, top(cx) + depth(cx) / 2, .375 * (band - LEFT), place)
    lit = lambda color: [(offset, hex_color([c * light for c in rgb(color)])) for offset, light in LIGHT]
    defs = (gradient("a-red", LEFT, 0, RIGHT, 0, lit(APPLE_RED)) + gradient("a-blue", LEFT, 0, RIGHT, 0, lit(APPLE_BLUE))
            + gradient("a-white", LEFT, 0, RIGHT, 0, lit("#ffffff"))
            + f'<clipPath id="a-flag"><path d="{outline}"/></clipPath>'
            f'<clipPath id="a-band"><rect x="0" y="-20" width="{band:.2f}" height="300"/></clipPath>'
            '<filter id="a-soft" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="3"/></filter>'
            '<filter id="a-softer" x="-10%" y="-20%" width="120%" height="140%"><feGaussianBlur stdDeviation="6"/></filter>')
    _, bottom = edge(1, LEFT, RIGHT)
    body = (f'<g clip-path="url(#a-flag)">'
            f'<rect x="0" y="-20" width="{APPLE_BOX[2]}" height="300" fill="url(#a-red)"/>'
            f'<path fill="url(#a-white)" d="{white}"/>'
            f'<rect x="0" y="-20" width="{band:.2f}" height="300" fill="url(#a-blue)" clip-path="url(#a-band)"/>'
            f'<path fill="url(#a-white)" d="{texas_star}"/>'
            # Apple's soft inner shadow: all round, and heavier along the bottom edge.
            f'<path d="{outline}" fill="none" stroke="#000" stroke-opacity=".3" stroke-width="10" filter="url(#a-soft)"/>'
            f'<path d="M{LEFT:.2f} {top(LEFT) + depth(LEFT):.2f}{bottom}" fill="none" stroke="#000" stroke-opacity=".42" '
            f'stroke-width="24" filter="url(#a-softer)"/></g>')
    width, height = APPLE_BOX[2], APPLE_BOX[3]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">'
           f'<title>Texas</title><defs>{defs}</defs>{body}</svg>\n')
    (STATIC / "flag-us-tx-apple.svg").write_text(svg, encoding="utf-8")
    return {"width": width / APPLE_EM, "height": height / APPLE_EM, "left": APPLE_BOX[0] / APPLE_EM,
            "right": (APPLE_EM - APPLE_BOX[0] - width) / APPLE_EM, "baseline": -APPLE_BASELINE / APPLE_EM}


if __name__ == "__main__":
    for style, box in (("noto", noto()), ("apple", apple())):
        print(f".region-flag.{style}{{width:{box['width']:.4f}em;height:{box['height']:.4f}em;"
              f"margin:0 {box['right']:.4f}em 0 {box['left']:.4f}em;vertical-align:{box['baseline']:.4f}em}}")
