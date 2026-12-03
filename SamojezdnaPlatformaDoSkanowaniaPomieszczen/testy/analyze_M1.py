#!/usr/bin/env python3
"""Analiza testu M1 (mapowanie pokoju w kształcie litery L, podrozdz. 8.4).

Użycie (z folderu testy):
    python3 analyze_M1.py
    python3 analyze_M1.py --dane dane --wyniki wyniki

Wejście:
    dane/przejazdy.csv  - start, poza zgłoszona i pomiar taśmą dla każdego przejazdu
    dane/mapy/*.png     - mapy zapisane przyciskiem "Zapisz PNG" w zakładce mapowanie
Wyjście:
    M1_tabela.tex - tab. 8.5 (LaTeX): położenie końcowe pojazdu i zgodność mapy z rzeczywistym obrysem
    M1_mapy.png   - rys. 8.6: mapy nałożone na rzeczywisty obrys pokoju
Funkcje wczytywania mapy i geometrii pokoju są w analyze_map.py (ten sam folder).
"""
import argparse
import glob
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D

from analyze_map import load_grid, cell_points, to_room, wall_dist, inside_room, ROOM, WALLS

PROG = .7          # p, od którego komórka jest zajęta (wolna: p <= 1 - PROG)
TOL_CM = 5         # tolerancja zgodności komórki ze ścianą
SZARY = '#808080'  # komórka nieznana (p = 0,5), jak w interfejsie


def rot(deg):
    a = np.radians(deg)
    return np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])


def styl():
    # krój jak w pracy (TeX Gyre Termes), jeśli jest zainstalowany; inaczej zwykły szeryfowy
    for f in glob.glob('/usr/share/texmf/fonts/opentype/public/tex-gyre/texgyretermes-*.otf'):
        font_manager.fontManager.addfont(f)
    names = {f.name for f in font_manager.fontManager.ttflist}
    plt.rcParams.update({
        'font.family': 'TeX Gyre Termes' if 'TeX Gyre Termes' in names else 'serif',
        'mathtext.fontset': 'stix', 'font.size': 10, 'axes.linewidth': .6,
        'xtick.direction': 'in', 'ytick.direction': 'in', 'xtick.top': True, 'ytick.right': True,
        'xtick.major.width': .6, 'ytick.major.width': .6, 'xtick.major.size': 3, 'ytick.major.size': 3,
        'legend.fancybox': False, 'legend.edgecolor': 'black', 'legend.framealpha': 1, 'pdf.fonttype': 42,
    })


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dane', default=here / 'dane', type=Path)
    ap.add_argument('--wyniki', default=here / 'wyniki', type=Path)
    a = ap.parse_args()
    a.wyniki.mkdir(parents=True, exist_ok=True)
    runs = pd.read_csv(a.dane / 'przejazdy.csv', sep=';')

    rows_pos, rows_map, grids = [], [], {}
    for r in runs.itertuples():
        st = np.array([r.start_x_cm, r.start_y_cm], float)
        p = load_grid(a.dane / r.plik_mapy)
        grids[r.przejazd] = p
        occ = to_room(cell_points(p >= PROG), st, r.kurs_startu_st)
        free = to_room(cell_points(p <= 1 - PROG), st, r.kurs_startu_st)
        d = wall_dist(occ)
        dmin = d.min(1)
        w_near, cnt = np.unique(d.argmin(1)[dmin <= 2 * TOL_CM], return_counts=True)
        # od ściany najczęściej trafianej (tej, do której pojazd dojechał), dalej zgodnie z ruchem wskazówek zegara
        first = w_near[np.argmax(cnt)]
        seen = [WALLS[(first - k) % len(WALLS)] for k in range(len(WALLS)) if (first - k) % len(WALLS) in w_near]
        rows_map.append({
            'przejazd': r.przejazd, 'komorki_zajete': len(occ),
            'srednia_cm': dmin.mean(), 'mediana_cm': np.median(dmin), 'P95_cm': np.percentile(dmin, 95),
            'maks_cm': dmin.max(), f'udzial_do_{TOL_CM}cm_proc': 100 * (dmin <= TOL_CM).mean(),
            'wolne_poza_pokojem_proc': 100 * (~inside_room(free)).mean(),
            'widoczne_sciany': ', '.join(s.replace(' cm', '') for s in seen),
        })
        if pd.notna(r.rz_x_cm):
            od = rot(r.kurs_startu_st) @ np.array([r.poza_zgl_x_cm, r.poza_zgl_y_cm]) + st
            e = np.array([r.rz_x_cm, r.rz_y_cm]) - od
            rows_pos.append({
                'przejazd': r.przejazd, 'zakonczenie': r.zakonczenie,
                'odom_x_cm': od[0], 'odom_y_cm': od[1], 'rz_x_cm': r.rz_x_cm, 'rz_y_cm': r.rz_y_cm,
                'eps_x_cm': e[0], 'eps_y_cm': e[1], 'roznica_cm': np.hypot(*e),
                'kurs_koncowy_pokoj_st': (r.kurs_startu_st + r.poza_zgl_theta_st + 180) % 360 - 180,
            })

    # tab. 8.5: przejazdy w kolumnach, jak w pracy
    pos, mp = pd.DataFrame(rows_pos).set_index('przejazd'), pd.DataFrame(rows_map).set_index('przejazd')
    c = lambda v, n=1: f'{v:.{n}f}'.replace('.', ',')
    g = lambda v: f'{v:g}'.replace('.', ',')  # zmierzone: bez zbędnych zer
    tab = pd.DataFrame({n: {
        'Zakończenie': pos.zakonczenie[n],
        'Położenie wg odometrii [cm]': f'({c(pos.odom_x_cm[n])}; {c(pos.odom_y_cm[n])})',
        'Położenie zmierzone [cm]': f'({g(pos.rz_x_cm[n])}; {g(pos.rz_y_cm[n])})',
        'Różnica [cm]': c(pos.roznica_cm[n]),
        'Komórki zajęte': str(mp.komorki_zajete[n]),
        'Średnia odległość od ściany [cm]': c(mp.srednia_cm[n]),
        'Mediana odległości od ściany [cm]': c(mp.mediana_cm[n]),
        f'Komórki do {TOL_CM} cm od ściany [%]': c(mp[f'udzial_do_{TOL_CM}cm_proc'][n], 0),
        'Widoczne ściany [cm]': mp.widoczne_sciany[n],
    } for n in pos.index})
    tex = lambda t: str(t).replace('%', r'\%').replace(' cm od', r'\,cm od')
    sekcja = lambda t: rf'        \multicolumn{{{len(tab.columns) + 1}}}{{|l|}}{{\textbf{{{t}}}}} \\ \hline'
    wiersz = lambda nazwa: '        ' + ' & '.join([tex(nazwa)] + [tex(v) for v in tab.loc[nazwa]]) + r' \\ \hline'
    kol = r'>{\centering\arraybackslash}m{0.14\linewidth}'
    linie = [
        r'\begin{table}[htb]',
        r'  \caption{Przejazdy testowe: położenie końcowe pojazdu i zgodność mapy z rzeczywistym obrysem pokoju}',
        r'  \centering',
        r'  \small',
        r'  \begin{tabular}{|>{\raggedright\arraybackslash}m{0.28\linewidth}|' + '|'.join([kol] * len(tab.columns)) + '|}',
        r'        \hline',
        '        ' + ' & '.join([r'\textbf{Nr przejazdu}'] + [rf'\textbf{{{n}}}' for n in tab.columns]) + r' \\ \hline',
        sekcja('Położenie końcowe'),
        *[wiersz(n) for n in tab.index[:4]],
        sekcja('Zgodność mapy z obrysem pokoju'),
        *[wiersz(n) for n in tab.index[4:]],
        r'  \end{tabular}',
        r'  \label{tab:8-PrzejazdyTestoweIIchWyniki}',
        r'\end{table}',
    ]
    (a.wyniki / 'M1_tabela.tex').write_text('\n'.join(linie) + '\n', encoding='utf-8')
    print('\n'.join(linie))

    # rys. 8.6: przejazdy ze zmierzonym położeniem końcowym
    styl()
    plot = runs[runs.rz_x_cm.notna()]
    fig, axg = plt.subplots(2, 2, figsize=(5.9, 6.6))
    for n, (ax, r) in enumerate(zip(axg.ravel(), plot.itertuples())):
        p, st = grids[r.przejazd], np.array([r.start_x_cm, r.start_y_cm], float)
        known = np.abs(p - .5) > .02
        pts = to_room(cell_points(known), st, r.kurs_startu_st)
        ax.set_facecolor(SZARY)
        ax.scatter(pts[:, 0], pts[:, 1], c=1 - p[known], cmap='gray', vmin=0, vmax=1,
                   s=5.2, marker='s', linewidths=0, zorder=2)
        ax.plot(*np.vstack((ROOM, ROOM[:1])).T, color='black', lw=1.1, ls=(0, (4, 2)), zorder=3)
        od = rot(r.kurs_startu_st) @ np.array([r.poza_zgl_x_cm, r.poza_zgl_y_cm]) + st
        first = r.przejazd == plot.przejazd.min()
        ax.plot(*st, 'o' if first else 's', color='black', ms=4.5, zorder=4)
        ax.annotate('S1' if first else f'S2–{plot.przejazd.max()}', st, xytext=(0, -9),
                    textcoords='offset points', ha='center', va='top', fontsize=8, zorder=4)
        ax.plot(*od, 'x', color='black', ms=6, mew=1.3, zorder=5)
        ax.plot(r.rz_x_cm, r.rz_y_cm, '+', color='black', ms=8, mew=1.3, zorder=5)
        ax.set_xlim(-15, 160); ax.set_ylim(-15, 155); ax.set_aspect('equal')
        ax.set_xticks(range(0, 161, 40)); ax.set_yticks(range(0, 141, 20))
        ax.tick_params(labelsize=8)
        ax.set_xlabel('$x$ [cm]', fontsize=9, labelpad=1)
        ax.set_ylabel('$y$ [cm]', fontsize=9, labelpad=1)
        ax.text(.5, -.2, f'({"abcd"[n]}) przejazd {r.przejazd}', transform=ax.transAxes,
                ha='center', va='top', fontsize=10)
    h = [Line2D([], [], color='black', lw=1.1, ls=(0, (4, 2)), label='rzeczywisty obrys'),
         Line2D([], [], marker='x', color='black', ls='', ms=6, mew=1.3, label='koniec wg odometrii'),
         Line2D([], [], marker='+', color='black', ls='', ms=8, mew=1.3, label='koniec zmierzony'),
         Line2D([], [], marker='s', color='white', mec='black', mew=.6, ls='', ms=6, label='komórka wolna'),
         Line2D([], [], marker='s', color=SZARY, mec='black', mew=.6, ls='', ms=6, label='komórka nieznana'),
         Line2D([], [], marker='s', color='black', ls='', ms=6, label='komórka zajęta')]
    fig.legend(handles=h, loc='lower center', ncol=3, fontsize=8, handletextpad=.4, columnspacing=1.2)
    fig.subplots_adjust(left=.09, right=.98, top=.99, bottom=.16, hspace=.36, wspace=.28)
    fig.savefig(a.wyniki / 'M1_mapy.png', dpi=200)


if __name__ == '__main__':
    main()
