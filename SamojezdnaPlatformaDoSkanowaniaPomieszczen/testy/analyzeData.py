#!/usr/bin/env python3
"""
Analiza wyników badań do rozdz. 8 pracy inżynierskiej
"Samojezdna platforma do skanowania pomieszczeń".

Z logów zapisanych w przeglądarce (t_ms;kier;linia) skrypt liczy wyniki badań
S3 (sonar), D1 (przejechana odległość), K1 (kurs) i T1 (trasa zamknięta)
i zapisuje gotowy kod LaTeX tabel i wykresów (pgfplots) do folderu wyniki/.
Każdy plik .tex wstawia się do rozdziału przez \\input{wyniki/<nazwa>}.

Użycie (z folderu testy):
    python3 analyzeData.py                              # dane/*.csv -> wyniki/
    python3 analyzeData.py --dane dane --wyniki wyniki

Założenia:
    - D1: rzeczywista odległość = zadana (1 m, 2 m), zatrzymanie przy znaczniku na podłodze;
    - K1: rzeczywisty obrót = zadany (pojazd korygowany do znaczników na podłodze);
          przy powtórzonym przejeździe o tej samej etykiecie liczy się ostatnia próba;
    - T1: różnice pozy końcowej (rzeczywista − zgłoszona) zmierzone ręcznie, wpisane w T1_ROZNICE.
"""
import argparse
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

# ============================== KONFIGURACJA ==============================
PLIKI = {"S3": "S3.csv", "D1": "D1.csv", "K1": "K1.csv", "T1": "T1.csv"}

# S3 – szerokość wiązki
S3_ODL_MM = 1000   # [mm] odległość obiektu od sonaru
S3_TOL_MM = 50     # [mm] pomiar w tej odległości od obiektu = wykrycie
S3_PROG = 0.5      # odsetek przejść z wykryciem, aby kąt należał do pasa wykrycia
ALFA_SPEC = 7.5    # [°] kąt połówkowy wiązki ze specyfikacji HC-SR04

# D1, K1, T1
POZA_PO_MS = 1000  # [ms] poza końcowa = pierwsze A:POS po tylu ms od znacznika "koniec"
K1_POWTORZENIA = "ostatnia"   # "ostatnia" – przy powtórzonej etykiecie liczy się ostatnia próba,
                              # "wszystkie" – wszystkie próby

# T1: różnica poza RZECZYWISTA − ZGŁOSZONA na końcu przejazdu: (dx [cm], dy [cm], dθ [°]).
# Klucz = kierunek z etykiety w logu ("T1 CW ..." / "T1 CCW ...").
T1_ROZNICE = {
    "CW": (0.5, 38.0, 1.0),
    "CCW": (0.0, -18.5, -13.6),
}
T1_BOK_MM = 1000   # [mm] bok kwadratu
T1_PUNKTOW = 90    # przybliżona liczba punktów trasy na wykresie
# ==========================================================================

OUT = Path(__file__).resolve().parent / "wyniki"


# ------------------------------- formatowanie -------------------------------
def txt(v, d):
    """Liczba w tekście tabeli, przecinek dziesiętny: 980,9 (ujemne jako $-19{,}1$)."""
    if round(v, d) < 0:
        return mat(v, d)
    return f"{abs(v):.{d}f}".replace(".", ",")


def mat(v, d, znak=False):
    """Liczba w trybie matematycznym: $-0{,}56$, ze znakiem: $+0{,}75$."""
    r = round(v, d)
    z = "-" if r < 0 else ("+" if znak else "")
    return f"${z}{abs(r):.{d}f}$".replace(".", "{,}")


def num(v, d):
    """Liczba bez $ z {,} – do wstawienia wewnątrz wyrażenia matematycznego."""
    r = round(v, d)
    return ("-" if r < 0 else "") + f"{abs(r):.{d}f}".replace(".", "{,}")


def kat(v):
    """Kąt całkowity lub z jednym miejscem po przecinku, bez $."""
    return f"{v:.0f}" if abs(v - round(v)) < 1e-9 else num(v, 1)


def pkt(pary, d=1, dx=None):
    """Współrzędne pgfplots: (x,y) (x,y) ... (dx – miejsca po przecinku dla x, domyślnie jak d)."""
    dx = d if dx is None else dx
    return " ".join(f"({x:.{dx}f},{y:.{d}f})" for x, y in pary)


def zapisz(nazwa, kod):
    (OUT / f"{nazwa}.tex").write_text(kod.rstrip() + "\n", encoding="utf-8")
    print(f"  zapisano {nazwa}.tex")


def wrap(a):
    """Kąt sprowadzony do przedziału (-180, 180]."""
    return -((-np.asarray(a, dtype=float) + 180) % 360 - 180)


# -------------------------------- wczytywanie -------------------------------
def wczytaj_log(sciezka):
    for enc in ("utf-8-sig", "cp1250"):
        try:
            df = pd.read_csv(sciezka, sep=";", encoding=enc, dtype=str,
                             on_bad_lines="skip", engine="python")
            break
        except UnicodeDecodeError:
            continue
    df.columns = [c.strip() for c in df.columns]
    df["t_ms"] = pd.to_numeric(df["t_ms"], errors="coerce")
    df["kier"] = df["kier"].str.strip()
    df["linia"] = df["linia"].astype(str).str.strip()
    return df.dropna(subset=["t_ms"]).sort_values("t_ms").reset_index(drop=True)


def wiadomosci(df, typ, kolumny):
    w = df[(df.kier == "RX") & df.linia.str.startswith(f"A:{typ}:")]
    if w.empty:
        return pd.DataFrame(columns=["t_ms"] + kolumny, dtype=float)
    wart = w.linia.str.split(":", n=2).str[2].str.split(",", expand=True)
    wart = wart.iloc[:, : len(kolumny)].apply(pd.to_numeric, errors="coerce")
    wart.columns = kolumny[: wart.shape[1]]
    out = pd.concat([w[["t_ms"]].reset_index(drop=True), wart.reset_index(drop=True)], axis=1)
    return out.dropna().reset_index(drop=True)


def pozy(df):
    p = wiadomosci(df, "POS", ["x", "y", "th", "v"])
    p["th"] = p["th"] / 100.0          # 0,01° -> °
    return p


def znaczniki(df):
    return df[df.kier == "MARK"][["t_ms", "linia"]].reset_index(drop=True)


def przejazdy(df, test):
    """Lista (etykieta startu, t_start, t_koniec) dla znaczników danego testu."""
    wynik, start = [], None
    for _, r in znaczniki(df).iterrows():
        tekst = r.linia.lower()
        if "koniec" in tekst:
            if start is not None and start[0].lower().startswith(test.lower()):
                wynik.append((start[0], start[1], r.t_ms))
            start = None
        elif "róg" in tekst or "rog" in tekst:
            continue
        else:
            start = (r.linia, r.t_ms)
    return wynik


def poza_startowa(df, pos, t0, t1):
    """Poza tuż przed pierwszą komendą ruchu po znaczniku startu (po ewentualnym RESETPOS)."""
    ruch = df[(df.kier == "TX") & (df.t_ms > t0) & (df.t_ms < t1)
              & df.linia.str.match(r"W:MOTOR:(?!0,0\b)")]
    t_ruch = ruch.t_ms.iloc[0] if not ruch.empty else t0
    p = pos[(pos.t_ms < t_ruch) & (pos.t_ms > t0 - 5000)]
    if p.empty:
        p = pos[pos.t_ms > t0]
    return p.iloc[-1] if len(p) else None


def poza_koncowa(pos, t):
    p = pos[pos.t_ms > t + POZA_PO_MS]
    return None if p.empty else p.iloc[0]


# ================================== S3 =====================================
def analiza_S3(df):
    print("\n=== S3 – sonar ===")
    dist = wiadomosci(df, "DIST", ["k", "d", "x", "y", "th"])
    m = znaczniki(df)
    t_kol = list(m.t_ms[1:]) + [np.inf]
    dist["seria"] = 0
    nr = 0
    for (_, r), t1 in zip(m.iterrows(), t_kol):
        if r.linia.strip().lower().startswith("s3"):
            nr += 1
            dist.loc[(dist.t_ms > r.t_ms) & (dist.t_ms < t1), "seria"] = nr
    dist = dist[dist.seria > 0].copy()
    dist["wykr"] = (dist.d - S3_ODL_MM).abs() < S3_TOL_MM
    dist["kier_serwa"] = np.sign(dist.groupby("seria").k.diff())

    g = dist.groupby("k").agg(n=("d", "size"), wykrycia=("wykr", "sum"))
    g["proc"] = 100 * g.wykrycia / g.n
    krok = float(np.median(np.diff(g.index.values)))

    w = g[g.proc >= 100 * S3_PROG].index.values
    grupy = np.split(w, np.where(np.diff(w) > 3 * krok)[0] + 1)
    pas_k = min(grupy, key=lambda a: np.min(np.abs(a - 90)))
    k_min, k_max = float(pas_k.min()), float(pas_k.max())
    szer = k_max - k_min
    srodek = (k_min + k_max) / 2

    pas = dist[(dist.k >= k_min) & (dist.k <= k_max)]
    d_pas = pas[pas.wykr].d
    bez_echa = 100 * (pas.d == 0).mean()
    wprost = dist[(dist.k == 90) & (dist.d > 0)].d

    print(f"pomiarów: {len(dist)}, serie: {dist.seria.nunique()}, krok {krok:g}°")
    for s, gr in dist.groupby("seria"):
        print(f"  seria {s}: {len(gr)} pomiarów, {(gr.t_ms.max()-gr.t_ms.min())/1000:.0f} s, "
              f"wykrycie w pasie {100*gr[(gr.k >= k_min) & (gr.k <= k_max)].wykr.mean():.1f}%")
    print(f"na wprost: n={len(wprost)}, średnia {wprost.mean()/10:.2f} cm, σ {wprost.std()/10:.2f} cm, "
          f"zakres {wprost.min()/10:.1f}–{wprost.max()/10:.1f} cm")
    print(f"pas wykrycia {k_min:g}°–{k_max:g}° ({szer:g}°), środek {srodek:g}°, "
          f"odległość {d_pas.min()/10:.1f}–{d_pas.max()/10:.1f} cm, bez echa {bez_echa:.1f}%")
    zera = pas[pas.d == 0]
    if len(zera):
        print(f"  brak echa przy kątach {sorted(zera.k.unique().astype(int).tolist())}; "
              f"ruch serwa w stronę malejących kątów: {(zera.kier_serwa < 0).sum()}/{len(zera)}")
    inne = dist[(dist.d > 0) & ~dist.wykr]
    if len(inne):
        print(f"  inne przeszkody: {inne.d.min()/10:.0f}–{inne.d.max()/10:.0f} cm")

    # --- wykres
    slupki = " ".join(f"({int(k)},{v:.0f})" for k, v in g.proc.items())
    e = dist[dist.d > 0]

    def uklad_pojazdu(maska):
        sr = e[maska].groupby("k").d.mean()
        return [(-math.sin(math.radians(k - 90)) * v / 10, math.cos(math.radians(k - 90)) * v / 10)
                for k, v in sr.items()]

    obiekt = pkt(uklad_pojazdu(e.wykr))
    inne_p = pkt(uklad_pojazdu(~e.wykr))
    kmin_os, kmax_os = g.index.min() - krok, g.index.max() + krok

    zapisz("fig_8-WynikiBadaniaSzerokosciWiazkiSonaru", rf"""
\begin{{figure}}[htbp]
  \centering
  \begin{{tikzpicture}}
    \begin{{axis}}[
        name=wykr,
        width=0.7\textwidth, height=4cm,
        ybar, bar width=1.4pt,
        xmin={kmin_os:g}, xmax={kmax_os:g}, ymin=0, ymax=110,
        xlabel={{kąt serwomechanizmu [$^\circ$]\\[2pt](a)}},
        xlabel style={{align=center}},
        ylabel={{wykrycie obiektu [\%]}},
        xtick={{30,60,90,120,150}},
        grid=major, grid style={{gray!20}},
        /pgf/number format/use comma,
      ]
      \addplot[fill=gray!60, draw=gray!80] coordinates {{
        {slupki}
      }};
      \draw[dashed] (axis cs:{kmin_os:g},{100*S3_PROG:g}) -- (axis cs:{kmax_os:g},{100*S3_PROG:g});
      \draw[thin] (axis cs:90,0) -- (axis cs:90,110);
    \end{{axis}}

    \begin{{axis}}[
        at={{(wykr.south)}}, anchor=north, yshift=-2.2cm,
        width=0.7\textwidth, height=5.5cm,
        axis equal image,
        xmin=-100, xmax=170, ymin=-10, ymax=115,
        xlabel={{w bok [cm]\\[2pt](b)}},
        xlabel style={{align=center}},
        ylabel={{na wprost [cm]}},
        grid=major, grid style={{gray!20}},
        /pgf/number format/use comma,
        legend style={{font=\scriptsize, at={{(0.98,0.03)}}, anchor=south east, cells={{anchor=west}}}},
      ]
      \addplot[only marks, mark=*, mark size=1pt, black] coordinates {{
        {obiekt}
      }};
      \addlegendentry{{pomiary - obiekt}}
      \addplot[only marks, mark=o, mark size=1pt, gray] coordinates {{
        {inne_p}
      }};
      \addlegendentry{{pomiary - inne przeszkody}}
      \addplot[only marks, mark=square*, mark size=2.5pt, black] coordinates {{(0,{S3_ODL_MM/10:g})}};
      \addlegendentry{{obiekt}}
      \addplot[only marks, mark=triangle*, mark size=3pt, black] coordinates {{(0,0)}};
      \addlegendentry{{sonar}}
    \end{{axis}}
  \end{{tikzpicture}}
  \caption{{Wyniki badania szerokości wiązki sonaru: (a) odsetek pomiarów, w których wykryto obiekt, w funkcji kąta serwomechanizmu (linia przerywana - próg {100*S3_PROG:g}\%); (b) średnie wyniki pomiarów dla każdego kąta przeniesione do układu pojazdu (oś pionowa - kierunek na wprost, dodatnie wartości w bok - prawa strona)}}
  \label{{fig:8-WynikiBadaniaSzerokosciWiazkiSonaru}}
\end{{figure}}
""")

    # --- tabela
    zapisz("tab_8-WynikiBadaniaSonaru", rf"""
\begin{{table}}[htbp]
  \caption{{Wyniki badania sonaru}}
  \centering
  \small
  \begin{{tabular}}{{|>{{\centering\arraybackslash}}m{{0.55\textwidth}}|>{{\centering\arraybackslash}}m{{0.25\textwidth}}|}}
    \hline
    \textbf{{Wielkość}} & \textbf{{Wartość}} \\
    \hline
    średnia odległość na wprost ({len(wprost)} pomiary) & ${num(wprost.mean()/10, 2)}\,\mathrm{{cm}}$ \\ \hline
    odchylenie standardowe na wprost & ${num(wprost.std()/10, 2)}\,\mathrm{{cm}}$ \\ \hline
    zakres kątów z wykryciem obiektu ($\geq {100*S3_PROG:g}\%$ przejść) & ${kat(k_min)}^\circ$-${kat(k_max)}^\circ$ \\ \hline
    szerokość pasa wykrycia & ${kat(szer)}^\circ$ \\ \hline
    kąt połówkowy $\alpha$ - zmierzony / ze specyfikacji & ${kat(szer/2)}^\circ$ / ${kat(ALFA_SPEC)}^\circ$ \\ \hline
    środek pasa wykrycia (oś pojazdu: $90^\circ$) & ${kat(srodek)}^\circ$ \\ \hline
    odległość mierzona w pasie wykrycia & ${num(d_pas.min()/10, 1)}-{num(d_pas.max()/10, 1)}\,\mathrm{{cm}}$ \\ \hline
    pomiary bez echa w pasie wykrycia & ${num(bez_echa, 1)}\%$ \\ \hline
  \end{{tabular}}
  \label{{tab:8-WynikiBadaniaSonaru}}
\end{{table}}
""")


# ================================== D1 =====================================
def analiza_D1(df):
    print("\n=== D1 – przejechana odległość ===")
    pos = pozy(df)
    wiersze = []
    for etyk, t0, t1 in przejazdy(df, "D1"):
        p, p0 = poza_koncowa(pos, t1), poza_startowa(df, pos, t0, t1)
        mt = re.search(r"([\d.,]+)\s*m\b", etyk)
        if p is None or p0 is None or not mt:
            print(f"  pomijam '{etyk}'")
            continue
        s_rz = float(mt.group(1).replace(",", ".")) * 1000
        # przemieszczenie w układzie pojazdu z chwili startu (działa też bez zerowania pozy)
        c, sn = math.cos(math.radians(p0.th)), math.sin(math.radians(p0.th))
        dx, dy = p.x - p0.x, p.y - p0.y
        s_zgl = math.hypot(dx, dy)
        wiersze.append({"etykieta": etyk, "s_rz": s_rz, "s_zgl": s_zgl,
                        "y": -sn * dx + c * dy, "dth": float(wrap(p.th - p0.th)),
                        "e": s_zgl - s_rz, "e_proc": 100 * (s_zgl - s_rz) / s_rz})
    t = pd.DataFrame(wiersze)
    t["nr"] = t.groupby("s_rz").cumcount() + 1
    print(t.round(2).to_string(index=False))

    rows, sigma_proc = [], []
    for s_rz, gr in t.groupby("s_rz"):
        sigma_proc.append(f"{txt(gr.e_proc.std(), 2)}\\% dla {s_rz/1000:g}\\,m")
        rows.append(f"        {s_rz/1000:g} & {len(gr)} & {txt(gr.s_zgl.mean(), 1)} & {txt(gr.s_zgl.std(), 1)} & "
                    f"{mat(gr.e.mean(), 1)} & {mat(gr.e_proc.mean(), 2)} & {txt(gr.e.abs().max(), 1)} & "
                    f"{txt(gr.y.mean(), 1)} & {txt(gr.dth.mean(), 2)} \\\\ \\hline")
        print(f"{s_rz/1000:g} m: błąd {gr.e.mean():.1f} mm ({gr.e_proc.mean():.2f}% ± {gr.e_proc.std():.2f}%)")
    k = (t.s_rz / t.s_zgl).mean()
    print(f"k = {k:.4f} → efektywna średnica koła {65*k:.2f} mm")

    zapisz("tab_8-WynikiBadaniaPrzejechanejOdleglosci", rf"""
\begin{{table}}[htbp]
      \caption{{Wyniki badania przejechanej odległości ($s_{{\text{{zgł}}}}$ - odległość zgłoszona przez pojazd, $e$ - błąd, $y_{{\text{{zgł}}}}$ i $\Delta\theta_{{\text{{zgł}}}}$ - zejście w bok i zmiana kursu zarejestrowane przez pojazd; odchylenie standardowe błędu względnego: {" i ".join(sigma_proc)})}}
      \centering
      \small
      \begin{{tabular}}{{|*{{9}}{{>{{\centering\arraybackslash}}m{{0.075\textwidth}}|}}}}
        \hline
        $s_{{\text{{rz}}}}$ [m] & $n$ & $\bar{{s}}_{{\text{{zgł}}}}$ [mm] & $\sigma$ [mm] & $\bar{{e}}$ [mm] & $\bar{{e}}$ [\%] & $|e|_{{\max}}$ [mm] & $\bar{{y}}_{{\text{{zgł}}}}$ [mm] & $\overline{{\Delta\theta}}_{{\text{{zgł}}}}$ [$^\circ$] \\
        \hline
{chr(10).join(rows)}
      \end{{tabular}}
      \label{{tab:8-WynikiBadaniaPrzejechanejOdleglosci}}
    \end{{table}}
""")

    znaczki = ["mark=*, black", "mark=square*, gray", "mark=triangle*, black", "mark=diamond*, gray"]
    serie = []
    for i, (s_rz, gr) in enumerate(t.groupby("s_rz")):
        serie.append(f"          \\addplot[only marks, {znaczki[i % 4]}] coordinates "
                     f"{{{pkt(zip(gr.nr, gr.e / 10), 2, dx=0)}}};\n"
                     f"          \\addlegendentry{{{s_rz/1000:g}\\,m}}")
    ymin = min(-14, math.floor(t.e.min() / 10) - 1)
    zapisz("fig_8-BladPrzejechanejOdleglosci", rf"""
\begin{{figure}}[htbp]
      \centering
      \begin{{tikzpicture}}
        \begin{{axis}}[
            width=0.55\textwidth, height=4.5cm,
            xmin=0.5, xmax={t.nr.max() + 0.5:g}, ymin={ymin}, ymax=0,
            xtick={{{",".join(str(i) for i in range(1, t.nr.max() + 1))}}},
            xlabel={{numer przejazdu}},
            ylabel={{błąd odległości $e$ [cm]}},
            grid=major, grid style={{gray!20}},
            legend style={{font=\small, at={{(1.03,1)}}, anchor=north west}},
            /pgf/number format/use comma,
          ]
{chr(10).join(serie)}
        \end{{axis}}
      \end{{tikzpicture}}
      \caption{{Błąd przejechanej odległości w kolejnych przejazdach}}
      \label{{fig:8-BladPrzejechanejOdleglosci}}
    \end{{figure}}
""")


# ================================== K1 =====================================
def analiza_K1(df):
    print("\n=== K1 – kurs ===")
    pos = pozy(df)
    wiersze = []
    for etyk, t0, t1 in przejazdy(df, "K1"):
        p, p0 = poza_koncowa(pos, t1), poza_startowa(df, pos, t0, t1)
        mt = re.search(r"K1\s*([+-]?\s*\d+)", etyk, re.I)
        if p is None or p0 is None or not mt:
            print(f"  pomijam '{etyk}'")
            continue
        cel = float(mt.group(1).replace(" ", ""))
        d_th = float(wrap(p.th - p0.th))
        obrot = cel + float(wrap(d_th - cel))     # wielokrotność 360° wg kąta zadanego
        wiersze.append({"etykieta": etyk.strip(), "cel": cel, "e": obrot - cel})
    t = pd.DataFrame(wiersze)
    if K1_POWTORZENIA == "ostatnia":
        powt = t[t.duplicated("etykieta", keep="last")]
        for _, r in powt.iterrows():
            print(f"  powtórzona próba '{r.etykieta}' (e = {r.e:+.2f}°) – pomijam, liczy się ostatnia")
        t = t.drop_duplicates("etykieta", keep="last")

    kolejnosc = [90, -90, 360, -360]
    rows = []
    for cel in kolejnosc:
        gr = t[t.cel == cel]
        if gr.empty:
            continue
        rows.append(f"        ${cel:+.0f}^\\circ$ & {len(gr)} & {mat(gr.e.mean(), 2, znak=True)} & "
                    f"{txt(gr.e.std(), 2)} & {txt(gr.e.abs().max(), 2)} \\\\ \\hline")
        print(f"{cel:+.0f}°: n={len(gr)}, średnia {gr.e.mean():+.2f}°, σ {gr.e.std():.2f}°, "
              f"max {gr.e.abs().max():.2f}°")
    rows.append(f"        wszystkie & {len(t)} & {mat(t.e.mean(), 2, znak=True)} & {txt(t.e.std(), 2)} & "
                f"{txt(t.e.abs().max(), 2)} \\\\ \\hline")
    print(f"wszystkie: n={len(t)}, średnia {t.e.mean():+.2f}°, σ {t.e.std():.2f}°, "
          f"|e| ≤ 2°: {(t.e.abs() <= 2).sum()}/{len(t)}, |e| ≤ 1°: {(t.e.abs() <= 1).sum()}/{len(t)}")

    zapisz("tab_8-WynikiBadaniaKursu", rf"""
\begin{{table}}[htbp]
      \caption{{Wyniki badania kursu (błąd $e_\theta$ - różnica obrotu zgłoszonego i zadanego)}}
      \centering
      \small
      \begin{{tabular}}{{|c|c|c|c|c|}}
        \hline
        \textbf{{Obrót zadany}} & \textbf{{$n$}} & \textbf{{$\bar{{e}}_\theta$ [$^\circ$]}} & \textbf{{$\sigma$ [$^\circ$]}} & \textbf{{$|e_\theta|_{{\max}}$ [$^\circ$]}} \\
        \hline
{chr(10).join(rows)}
      \end{{tabular}}
      \label{{tab:8-WynikiBadaniaKursu}}
    \end{{table}}
""")

    x_poz = {-360: 1, -90: 2, 90: 3, 360: 4}
    linie = []
    for cel in kolejnosc:
        gr = t[t.cel == cel]
        if not gr.empty:
            linie.append("            " + pkt(((x_poz[cel], e) for e in gr.e), 2, dx=0))
    ylim = max(4.5, math.ceil(t.e.abs().max() * 2 + 1) / 2)
    zapisz("fig_8-BladKursu", rf"""
\begin{{figure}}[htbp]
      \centering
      \begin{{tikzpicture}}
        \begin{{axis}}[
            width=0.55\textwidth, height=4.5cm,
            xmin=0.5, xmax=4.5,
            xtick={{1,2,3,4}},
            xticklabels={{$-360^\circ$, $-90^\circ$, $+90^\circ$, $+360^\circ$}},
            ymin={-ylim:g}, ymax={ylim:g},
            xlabel={{obrót zadany}},
            ylabel={{błąd $e_\theta$ [$^\circ$]}},
            grid=major, grid style={{gray!20}},
            /pgf/number format/use comma,
          ]
          \addplot[only marks, mark=*, black, mark size=1.8pt] coordinates {{
{chr(10).join(linie)}
          }};
          \draw[thin] (axis cs:0.5,0) -- (axis cs:4.5,0);
        \end{{axis}}
      \end{{tikzpicture}}
      \caption{{Błąd kursu dla poszczególnych obrotów}}
      \label{{fig:8-BladKursu}}
    \end{{figure}}
""")


# ================================== T1 =====================================
def analiza_T1(df):
    print("\n=== T1 – trasa zamknięta ===")
    pos = pozy(df)
    wyniki = {}
    for etyk, t0, t1 in przejazdy(df, "T1"):
        p = poza_koncowa(pos, t1)
        seg = pos[(pos.t_ms >= t0) & (pos.t_ms <= t1)]
        if p is None or seg.empty:
            continue
        kier = "CCW" if "ccw" in etyk.lower() else "CW"
        z_trasy = "CW" if seg.y.min() < -T1_BOK_MM / 3 else ("CCW" if seg.y.max() > T1_BOK_MM / 3 else "?")
        if z_trasy != kier:
            print(f"  UWAGA: '{etyk}' oznaczony {kier}, z trasy wynika {z_trasy}")
        dx, dy, dth = T1_ROZNICE[kier]
        wyniki[kier] = {"p": p, "seg": seg, "dx": dx, "dy": dy, "dth": dth,
                        "droga": np.hypot(np.diff(seg.x), np.diff(seg.y)).sum() / 1000,
                        "r": math.hypot(dx, dy)}
        print(f"{kier}: poza zgłoszona ({p.x/10:.1f} cm; {p.y/10:.1f} cm; {p.th:.1f}°), "
              f"droga {wyniki[kier]['droga']:.2f} m, ε = ({dx}; {dy}) cm, εθ = {dth}°")
    e_max = max(w["r"] for w in wyniki.values())
    e_proc = 100 * e_max / (4 * T1_BOK_MM / 10)
    print(f"E_max = {e_max:.1f} cm ({e_proc:.1f}% trasy {4*T1_BOK_MM/1000:g} m)")

    rows = []
    for kier in ("CW", "CCW"):
        w = wyniki[kier]
        p = w["p"]
        rows.append(f"        {kier} & {txt(p.x/10, 1)}\\,cm; {txt(p.y/10, 1)}\\,cm; ${'+' if round(p.th, 1) > 0 else ''}{num(p.th, 1)}^\\circ$ & "
                    f"{txt(w['droga'], 2)} & {txt(w['dx'], 1)} & {txt(w['dy'], 1)} & "
                    f"{mat(w['dth'], 1, znak=True)} & {txt(w['r'], 1)} \\\\ \\hline")
    zapisz("tab_8-WynikiBadaniaTrasyZamknietej", rf"""
\begin{{table}}[htbp]
      \caption{{Wyniki badania trasy zamkniętej (kwadrat ${T1_BOK_MM/1000:g} \times {T1_BOK_MM/1000:g}$\,m)}}
      \centering
      \small
      \begin{{tabular}}{{|>{{\centering\arraybackslash}}m{{0.10\textwidth}}|>{{\centering\arraybackslash}}m{{0.18\textwidth}}|>{{\centering\arraybackslash}}m{{0.11\textwidth}}|>{{\centering\arraybackslash}}m{{0.08\textwidth}}|>{{\centering\arraybackslash}}m{{0.08\textwidth}}|>{{\centering\arraybackslash}}m{{0.08\textwidth}}|>{{\centering\arraybackslash}}m{{0.13\textwidth}}|}}
        \hline
        \textbf{{Kierunek}} & \textbf{{Poza zgłoszona}} $(x, y, \theta)$ & \textbf{{Droga wg odometrii}} [m] & $\varepsilon_x$ [cm] & $\varepsilon_y$ [cm] & $\varepsilon_\theta$ [$^\circ$] & $r_c$ [cm] \\
        \hline
{chr(10).join(rows)}
        \multicolumn{{6}}{{|r|}}{{$E_{{\max}}$ [cm] (błąd względny na trasie {4*T1_BOK_MM/1000:g}\,m)}} & {txt(e_max, 1)} ({txt(e_proc, 1)}\%) \\ \hline
      \end{{tabular}}
      \label{{tab:8-WynikiBadaniaTrasyZamknietej}}
    \end{{table}}
""")

    # wykres: oś pozioma = y, oś pionowa = x (jak w pracy), współrzędne (y, x) w cm
    def trasa(seg):
        s = seg[(seg.x.diff().abs() + seg.y.diff().abs()).fillna(1) > 0]
        krok = max(1, len(s) // T1_PUNKTOW)
        s = pd.concat([s.iloc[::krok], s.iloc[[-1]]])
        return pkt(zip(s.y / 10, s.x / 10))

    b = T1_BOK_MM / 10
    konce = {k: ((w["p"].y / 10 + w["dy"]), (w["p"].x / 10 + w["dx"])) for k, w in wyniki.items()}
    zapisz("fig_8-TrasyZarejestrowanePrzezPojazd", rf"""
\begin{{figure}}[htbp]
      \centering
      \begin{{tikzpicture}}
        \begin{{axis}}[
            width=0.75\textwidth, height=8cm,
            axis equal image,
            xmin=-130, xmax=115, ymin=-25, ymax=125,
            x dir=reverse,
            xtick={{-120,-80,...,120}}, ytick={{0,50,100}},
            xlabel={{$y$ [cm]}}, ylabel={{$x$ [cm]}},
            grid=major, grid style={{gray!20}},
            legend style={{font=\scriptsize, at={{(0.5,-0.22)}}, anchor=north, legend columns=3}},
            /pgf/number format/use comma,
          ]
          \addplot[gray, thin, dotted] coordinates {{(0,0) (0,{b:g}) ({b:g},{b:g}) ({b:g},0) (0,0)}};
          \addplot[gray, thin, dotted, forget plot] coordinates {{(0,0) (0,{b:g}) (-{b:g},{b:g}) (-{b:g},0) (0,0)}};
          \addlegendentry{{trasa zadana}}
          \addplot[black, thick, dashed] coordinates {{
            {trasa(wyniki["CW"]["seg"])}
          }};
          \addlegendentry{{CW - odometria}}
          \addplot[black, thick] coordinates {{
            {trasa(wyniki["CCW"]["seg"])}
          }};
          \addlegendentry{{CCW - odometria}}
          \addplot[only marks, mark=x, mark size=4pt, very thick, black] coordinates {{{pkt([konce["CW"]])}}};
          \addlegendentry{{CW - koniec rzecz.}}
          \addplot[only marks, mark=+, mark size=4pt, very thick, black] coordinates {{{pkt([konce["CCW"]])}}};
          \addlegendentry{{CCW - koniec rzecz.}}
        \end{{axis}}
      \end{{tikzpicture}}
      \caption{{Trasy zarejestrowane przez pojazd w badaniu trasy zamkniętej oraz rzeczywiste położenia końcowe}}
      \label{{fig:8-TrasyZarejestrowanePrzezPojazd}}
    \end{{figure}}
""")


# ================================== main ===================================
def main():
    global OUT
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--dane", default=here / "dane", type=Path, help="folder z plikami CSV")
    ap.add_argument("--wyniki", default=here / "wyniki", type=Path, help="folder na pliki .tex")
    a = ap.parse_args()
    folder = a.dane
    OUT = a.wyniki
    OUT.mkdir(parents=True, exist_ok=True)

    funkcje = {"S3": analiza_S3, "D1": analiza_D1, "K1": analiza_K1, "T1": analiza_T1}
    for test, plik in PLIKI.items():
        p = folder / plik
        if p.exists():
            funkcje[test](wczytaj_log(p))
        else:
            print(f"\n{plik}: brak pliku – pomijam {test}")
    print(f"\nWyniki zapisano w: {OUT.resolve()}")


if __name__ == "__main__":
    main()
