#!/usr/bin/env python3
"""Draw the app icon and splash screens for Android and iOS. Needs rsvg-convert."""
import pathlib
import subprocess
import tempfile

FRONTEND = pathlib.Path(__file__).resolve().parent.parent
RES = FRONTEND / 'android/app/src/main/res'
IOS = FRONTEND / 'ios/App/App/Assets.xcassets'

GREEN = '#1F6F5C'
GREEN_LIGHT, GREEN_DARK = '#2A8A72', '#175244'
WHITE, MINT = '#FFFFFF', '#BDE8D8'


def box(x, y, w, h):
    """A bar with fully rounded ends, as path data."""
    r = h / 2 if w > h else w / 2
    return (f'M{x + r},{y} H{x + w - r} A{r},{r} 0 0 1 {x + w},{y + r} V{y + h - r} '
            f'A{r},{r} 0 0 1 {x + w - r},{y + h} H{x + r} A{r},{r} 0 0 1 {x},{y + h - r} '
            f'V{y + r} A{r},{r} 0 0 1 {x + r},{y} Z')


# A balance scale on a 108 x 108 canvas, inside the 66-wide safe circle of Android adaptive icons.
FILLS = [
    (WHITE, box(51.4, 34, 5.2, 41)),                                   # post
    (WHITE, box(32, 37, 44, 4.8)),                                     # beam
    (WHITE, box(40, 72.4, 28, 5.6)),                                   # base
    (WHITE, 'M54,28.6 a4.6,4.6 0 1 1 0,9.2 a4.6,4.6 0 1 1 0,-9.2 Z'),  # pivot
    (MINT, 'M24.5,57 H44.5 A10,10 0 0 1 24.5,57 Z'),                   # left pan
    (MINT, 'M63.5,57 H83.5 A10,10 0 0 1 63.5,57 Z'),                   # right pan
]
STRINGS = 'M26.5,57 L34.5,40 L42.5,57 M65.5,57 L73.5,40 L81.5,57'


def mark():
    lines = (f'<path d="{STRINGS}" fill="none" stroke="{WHITE}" stroke-width="2.2" '
             'stroke-linecap="round" stroke-linejoin="round"/>')
    return lines + ''.join(f'<path d="{d}" fill="{c}"/>' for c, d in FILLS)


GRADIENT = (f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{GREEN_LIGHT}"/>'
            f'<stop offset="1" stop-color="{GREEN_DARK}"/></linearGradient></defs>')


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
            'Equilibrium</text></svg>')


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def android():
    paths = [f'    <path android:pathData="{STRINGS}" android:strokeColor="{WHITE}" android:strokeWidth="2.2"\n'
             '        android:strokeLineCap="round" android:strokeLineJoin="round" />']
    paths += [f'    <path android:pathData="{d}" android:fillColor="{c}" />' for c, d in FILLS]
    write(RES / 'drawable/ic_launcher_foreground.xml',
          '<?xml version="1.0" encoding="utf-8"?>\n'
          '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
          '    android:width="108dp" android:height="108dp"\n'
          '    android:viewportWidth="108" android:viewportHeight="108">\n' + '\n'.join(paths) + '\n</vector>\n')
    write(RES / 'drawable/ic_launcher_background.xml',
          '<?xml version="1.0" encoding="utf-8"?>\n'
          '<shape xmlns:android="http://schemas.android.com/apk/res/android">\n'
          f'    <gradient android:angle="315" android:startColor="{GREEN_LIGHT}" android:endColor="{GREEN_DARK}" />\n'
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


if __name__ == '__main__':
    android()
    ios()
    print('icons and splash screens written')
