#!/usr/bin/env python3
"""Draw the app icon, splash screens, notification icon, web logo and favicon. Needs rsvg-convert."""
import pathlib
import struct
import subprocess
import tempfile

FRONTEND = pathlib.Path(__file__).resolve().parent.parent
RES = FRONTEND / 'android/app/src/main/res'
IOS = FRONTEND / 'ios/App/App/Assets.xcassets'

GREEN = '#1F6F5C'
GREEN_LIGHT, GREEN_MID, GREEN_DARK = '#35B48C', '#1F7F66', '#0E4B3C'
WHITE, GOLD = '#FFFFFF', '#FFC95C'


def circle(cx, cy, r):
    return f'M{cx - r},{cy} a{r},{r} 0 1 0 {2 * r},0 a{r},{r} 0 1 0 {-2 * r},0 Z'


# Two people whose bodies join into the U of USplit, on a 108 x 108 canvas.
FILLS = [
    (WHITE, 'M31.5,51.5 A6.5,6.5 0 0 1 44.5,51.5 V57.5 A9.5,9.5 0 0 0 52.5,66.88 V79.95 A22.5,22.5 0 0 1 31.5,57.5 Z '
            + circle(38, 33.5, 7.2)),
    (GOLD, 'M76.5,51.5 A6.5,6.5 0 0 0 63.5,51.5 V57.5 A9.5,9.5 0 0 1 55.5,66.88 V79.95 A22.5,22.5 0 0 0 76.5,57.5 Z '
           + circle(70, 33.5, 7.2)),
]
# Sized and centred to stay inside the safe circle of Android adaptive icons.
SCALE, SHIFT_X, SHIFT_Y = 0.9, 5.4, 6.12


def mark():
    art = ''.join(f'<path d="{d}" fill="{c}"/>' for c, d in FILLS)
    return f'<g transform="translate({SHIFT_X} {SHIFT_Y}) scale({SCALE})">{art}</g>'


GRADIENT = (f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{GREEN_LIGHT}"/>'
            f'<stop offset=".5" stop-color="{GREEN_MID}"/><stop offset="1" stop-color="{GREEN_DARK}"/>'
            '</linearGradient></defs>')


def render(svg, out, width, height):
    with tempfile.NamedTemporaryFile('w', suffix='.svg') as f:
        f.write(svg)
        f.flush()
        subprocess.run(['rsvg-convert', '-w', str(width), '-h', str(height), '-o', str(out), f.name], check=True)


def icon(view, background):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}">{GRADIENT}{background}{mark()}</svg>')


def splash(width, height, basis):
    """Green screen with the mark and the app name, sized from `basis` pixels."""
    size = basis * 0.62 / 108
    x, y = width / 2 - 54 * size, height / 2 - basis * 0.05 - 54 * size
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">'
            f'<rect width="{width}" height="{height}" fill="{GREEN}"/>'
            f'<g transform="translate({x} {y}) scale({size})">{mark()}</g>'
            f'<text x="{width / 2}" y="{height / 2 + basis * 0.21}" text-anchor="middle" fill="{WHITE}" '
            f'font-family="Helvetica Neue, Helvetica, Arial" font-weight="500" font-size="{basis * 0.09}">'
            'USplit</text></svg>')


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def vector(size, view, scale, shift_x, shift_y, fills, note=''):
    """The mark as an Android vector drawable."""
    paths = '\n'.join(f'        <path android:pathData="{d}" android:fillColor="{c}" />' for c, d in fills)
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
            f'    android:width="{size}dp" android:height="{size}dp"\n'
            f'    android:viewportWidth="{view}" android:viewportHeight="{view}">\n{note}'
            f'    <group android:scaleX="{scale}" android:scaleY="{scale}"\n'
            f'        android:translateX="{shift_x}" android:translateY="{shift_y}">\n{paths}\n'
            '    </group>\n</vector>\n')


def android():
    write(RES / 'drawable/ic_launcher_foreground.xml', vector(108, 108, SCALE, SHIFT_X, SHIFT_Y, FILLS))
    write(RES / 'drawable/ic_stat_usplit.xml',
          vector(24, 24, 0.39, -9.06, -8.71, [(WHITE, d) for _, d in FILLS],
                 '    <!-- White on transparent: Android tints status bar icons itself. -->\n'))
    write(RES / 'drawable/ic_launcher_background.xml',
          '<?xml version="1.0" encoding="utf-8"?>\n'
          '<shape xmlns:android="http://schemas.android.com/apk/res/android">\n'
          f'    <gradient android:angle="315" android:startColor="{GREEN_LIGHT}"\n'
          f'        android:centerColor="{GREEN_MID}" android:endColor="{GREEN_DARK}" />\n'
          '</shape>\n')
    write(RES / 'values/ic_launcher_background.xml',
          '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n'
          f'    <color name="splash_background">{GREEN}</color>\n</resources>\n')
    adaptive = ('<?xml version="1.0" encoding="utf-8"?>\n'
                '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
                '    <background android:drawable="@drawable/ic_launcher_background"/>\n'
                '    <foreground android:drawable="@drawable/ic_launcher_foreground"/>\n'
                '    <monochrome android:drawable="@drawable/ic_launcher_foreground"/>\n'
                '</adaptive-icon>\n')
    write(RES / 'mipmap-anydpi-v26/ic_launcher.xml', adaptive)
    write(RES / 'mipmap-anydpi-v26/ic_launcher_round.xml', adaptive)
    # The template's own artwork: a version-specific copy would override the new foreground.
    (RES / 'drawable-v24/ic_launcher_foreground.xml').unlink(missing_ok=True)

    for density, px in {'mdpi': 48, 'hdpi': 72, 'xhdpi': 96, 'xxhdpi': 144, 'xxxhdpi': 192}.items():
        folder = RES / f'mipmap-{density}'
        (folder / 'ic_launcher_foreground.png').unlink(missing_ok=True)
        # Older Android versions use these as they are.
        render(icon('18 18 72 72', '<rect x="21" y="21" width="66" height="66" rx="14" fill="url(#g)"/>'),
               folder / 'ic_launcher.png', px, px)
        render(icon('18 18 72 72', '<circle cx="54" cy="54" r="34.5" fill="url(#g)"/>'),
               folder / 'ic_launcher_round.png', px, px)

    sizes = {'mdpi': (320, 480), 'hdpi': (480, 800), 'xhdpi': (720, 1280), 'xxhdpi': (960, 1600),
             'xxxhdpi': (1280, 1920)}
    for density, (w, h) in sizes.items():
        render(splash(w, h, w), RES / f'drawable-port-{density}/splash.png', w, h)
        render(splash(h, w, w), RES / f'drawable-land-{density}/splash.png', h, w)
    render(splash(480, 320, 320), RES / 'drawable/splash.png', 480, 320)


def ios():
    target = IOS / 'AppIcon.appiconset/AppIcon-512@2x.png'
    render(icon('14 14 80 80', '<rect x="14" y="14" width="80" height="80" fill="url(#g)"/>'), target, 1024, 1024)
    # App Store icons may not have an alpha channel.
    with tempfile.TemporaryDirectory() as tmp:
        jpg = pathlib.Path(tmp) / 'icon.jpg'
        for fmt, source, out in (('jpeg', target, jpg), ('png', jpg, target)):
            subprocess.run(['sips', '-s', 'format', fmt, '-s', 'formatOptions', 'best', str(source), '--out', str(out)],
                           check=True, capture_output=True)
    # Phones crop the square to their shape, so size the art for the narrow visible strip.
    for name in ('splash-2732x2732.png', 'splash-2732x2732-1.png', 'splash-2732x2732-2.png'):
        render(splash(2732, 2732, 1100), IOS / 'Splash.imageset' / name, 2732, 2732)


def web():
    tile = icon('18 18 72 72', '<rect x="18" y="18" width="72" height="72" rx="17" fill="url(#g)"/>')
    write(FRONTEND / 'public/logo.svg', tile + '\n')
    # An .ico file is a small index followed by the images, which may be PNGs.
    sizes, images = (16, 32, 48), []
    with tempfile.TemporaryDirectory() as tmp:
        for px in sizes:
            out = pathlib.Path(tmp) / f'{px}.png'
            render(tile, out, px, px)
            images.append(out.read_bytes())
    offset, index = 6 + 16 * len(sizes), b''
    for px, data in zip(sizes, images):
        index += struct.pack('<BBBBHHII', px, px, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    (FRONTEND / 'public/favicon.ico').write_bytes(struct.pack('<HHH', 0, 1, len(sizes)) + index + b''.join(images))


if __name__ == '__main__':
    android()
    ios()
    web()
    print('icons, splash screens and web logo written')
