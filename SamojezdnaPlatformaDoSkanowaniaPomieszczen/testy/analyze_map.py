#!/usr/bin/env python3
"""Analiza mapy z testu mapowania pokoju w kształcie litery L.

Wczytuje plik mapa_*.png zapisany w zakładce "mapowanie", przelicza komórki siatki zajętości
do układu pokoju i porównuje je z rzeczywistym obrysem ścian.

Użycie:
    python3 analyze_map.py dane/mapy/<plik>.png [--start 34 66] [--kurs 90] [--prog 0.7] [--tol 5]

Układ pokoju [cm]: lewy dolny róg = (0, 0), oś x wzdłuż ściany 143 cm, oś y wzdłuż ściany 140 cm.
--start: położenie osi pojazdu w chwili zerowania pozy, --kurs: kierunek osi x pozy w układzie pokoju
(90 = pojazd skierowany w stronę ściany 63 cm).
"""
import argparse
import numpy as np
from PIL import Image
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

# parametry siatki - takie same jak w page.cpp
CELL = 3.4          # MAP_CELL_CM
COLS = ROWS = 236   # ceil(MAP_SIZE_CM / MAP_CELL_CM)
SCALE = 4           # MAP_PNG_SCALE
ORIGIN = -COLS * CELL / 2

# obrys pokoju: kolejne wierzchołki i nazwy ścian (długość w cm)
ROOM = np.array([(0, 0), (143, 0), (143, 90), (63, 90), (63, 140), (0, 140)], float)
WALLS = [f'{np.hypot(*(ROOM[(k + 1) % 6] - ROOM[k])):.0f} cm' for k in range(6)]


def load_grid(path):
    """Zwraca prawdopodobieństwo zajętości p[j, i] (wiersz j = 0 na dole, jak w occGrid)."""
    g = np.asarray(Image.open(path).convert('L'), float)
    if g.shape != (ROWS * SCALE, COLS * SCALE):
        raise SystemExit(f'Nieoczekiwany rozmiar obrazu {g.shape[::-1]}, oczekiwano {COLS * SCALE}x{ROWS * SCALE}.')
    g = g[SCALE // 2::SCALE, SCALE // 2::SCALE]   # jeden piksel na komórkę
    return (1 - g / 255)[::-1]                      # PNG ma wiersz górny = największe y


def cell_points(mask):
    j, i = np.nonzero(mask)
    return np.column_stack((ORIGIN + (i + .5) * CELL, ORIGIN + (j + .5) * CELL))


def to_room(pts, start, heading_deg):
    a = np.radians(heading_deg)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    return pts @ R.T + start


def wall_dist(pts):
    """Odległość każdego punktu od każdej ściany: tablica [N, 6]."""
    a, b = ROOM, np.roll(ROOM, -1, axis=0)
    ab = b - a
    t = np.clip(((pts[:, None, :] - a) * ab).sum(-1) / (ab * ab).sum(-1), 0, 1)
    return np.linalg.norm(pts[:, None, :] - (a + t[..., None] * ab), axis=-1)


def inside_room(pts):
    x, y = pts[:, 0], pts[:, 1]
    return (x >= 0) & (y >= 0) & (((x <= 143) & (y <= 90)) | ((x <= 63) & (y <= 140)))


def best_fit(pts, cap=15.0):
    """Przesunięcie i obrót minimalizujące średnią (obciętą) odległość od ścian - zgrubnie, potem dokładnie."""
    c = pts.mean(0)
    best = (np.inf, 0, 0, 0)
    for rng, step, srng, sstep in ((10, 1, 20, 2), (1, .1, 2, .2)):
        r0, x0, y0 = best[1:]
        for da in np.arange(r0 - rng, r0 + rng + 1e-9, step):
            a = np.radians(da)
            R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
            q = (pts - c) @ R.T + c
            for dx in np.arange(x0 - srng, x0 + srng + 1e-9, sstep):
                for dy in np.arange(y0 - srng, y0 + srng + 1e-9, sstep):
                    e = np.minimum(wall_dist(q + (dx, dy)).min(1), cap).mean()
                    if e < best[0]:
                        best = (e, da, dx, dy)
    _, da, dx, dy = best
    a = np.radians(da)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    return (pts - c) @ R.T + c + (dx, dy), (dx, dy, da)


def metrics(occ, free, tol):
    d = wall_dist(occ)
    dmin = d.min(1)
    # pokrycie ścian: część długości ściany, przy której w odległości tol leży komórka zajęta
    cover = []
    for k in range(6):
        a, b = ROOM[k], ROOM[(k + 1) % 6]
        n = int(np.hypot(*(b - a)))
        s = a + np.linspace(0, 1, n + 1)[:, None] * (b - a)
        near = np.linalg.norm(s[:, None, :] - occ[None], axis=-1).min(1) <= tol
        cover.append(near.mean() * 100)
    return {
        'zajęte komórki': len(occ),
        'błąd średni [cm]': dmin.mean(),
        'mediana [cm]': np.median(dmin),
        'P95 [cm]': np.percentile(dmin, 95),
        'maks. [cm]': dmin.max(),
        f'komórki ≤ {tol:g} cm od ściany [%]': (dmin <= tol).mean() * 100,
        'komórki > 15 cm od ściany': int((dmin > 15).sum()),
        'wolne komórki poza pokojem [%]': (~inside_room(free)).mean() * 100 if len(free) else 0,
        'pokrycie ścian [%]': cover,
    }


def report(title, m):
    print(f'\n== {title} ==')
    for k, v in m.items():
        if k == 'pokrycie ścian [%]':
            print('  pokrycie ścian [%]:')
            for name, c in zip(WALLS, v):
                print(f'    ściana {name:>7}: {c:5.1f}')
            print(f'    średnio:         {np.mean(v):5.1f}')
        else:
            print(f'  {k}: {v:.1f}' if isinstance(v, float) else f'  {k}: {v}')


def draw(ax, p, start, heading, shift, title):
    # obraz siatki obrócony do układu pokoju: rysujemy każdą komórkę jako punkt o odcieniu 1 - p
    known = np.abs(p - .5) > .02
    pts = to_room(cell_points(known), start, heading)
    if shift is not None:
        c, (dx, dy, da) = shift
        a = np.radians(da)
        R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
        pts = (pts - c) @ R.T + c + (dx, dy)
    ax.set_facecolor('#808080')
    ax.scatter(pts[:, 0], pts[:, 1], c=1 - p[known], cmap='gray', vmin=0, vmax=1, s=16, marker='s', linewidths=0)
    ax.plot(*np.vstack((ROOM, ROOM[:1])).T, 'r-', lw=1.5, label='rzeczywisty obrys')
    ax.plot(*start, 'b+', ms=12, mew=2, label='start')
    ax.set_xlim(-30, 175); ax.set_ylim(-30, 170); ax.set_aspect('equal')
    ax.set_xlabel('x [cm]'); ax.set_ylabel('y [cm]'); ax.set_title(title)
    ax.grid(alpha=.3); ax.legend(loc='upper right', fontsize=8)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('png')
    ap.add_argument('--start', nargs=2, type=float, default=(34, 66), metavar=('X', 'Y'))
    ap.add_argument('--kurs', type=float, default=90)
    ap.add_argument('--prog', type=float, default=.7, help='p, od którego komórka jest zajęta (domyślnie 0,7)')
    ap.add_argument('--tol', type=float, default=5, help='tolerancja zgodności ze ścianą [cm]')
    ap.add_argument('--wynik', default=None, help='nazwa pliku z rysunkiem (domyślnie <png>_analiza.png)')
    a = ap.parse_args()

    start = np.array(a.start)
    p = load_grid(a.png)
    occ = to_room(cell_points(p >= a.prog), start, a.kurs)
    free = to_room(cell_points(p <= 1 - a.prog), start, a.kurs)
    if not len(occ):
        raise SystemExit('Brak zajętych komórek - sprawdź plik lub obniż --prog.')

    report('Mapa w układzie pokoju (poza z odometrii, bez korekty)', metrics(occ, free, a.tol))

    occ_fit, (dx, dy, da) = best_fit(occ)
    c = occ.mean(0)
    a_ = np.radians(da)
    R = np.array([[np.cos(a_), -np.sin(a_)], [np.sin(a_), np.cos(a_)]])
    free_fit = (free - c) @ R.T + c + (dx, dy)
    print(f'\nNajlepsze dopasowanie: przesunięcie ({dx:+.1f}, {dy:+.1f}) cm, obrót {da:+.1f}°')
    report('Mapa po dopasowaniu (błąd kształtu)', metrics(occ_fit, free_fit, a.tol))

    fig, axs = plt.subplots(1, 2, figsize=(12, 6))
    draw(axs[0], p, start, a.kurs, None, '(a) bez korekty')
    draw(axs[1], p, start, a.kurs, (c, (dx, dy, da)), f'(b) po dopasowaniu ({dx:+.1f}; {dy:+.1f}) cm, {da:+.1f}°')
    fig.tight_layout()
    out = a.wynik or a.png.rsplit('.', 1)[0] + '_analiza.png'
    fig.savefig(out, dpi=150)
    print(f'\nRysunek: {out}')


if __name__ == '__main__':
    main()
