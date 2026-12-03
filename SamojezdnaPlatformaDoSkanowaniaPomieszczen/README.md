# Samojezdna platforma do skanowania pomieszczeń

Praca inżynierska na temat "Samojezdna platforma do skanowania pomieszczeń". 

## Struktura plików
- SamojezdnaPlatformaDoSkanowaniaPomieszczen.pdf - praca inżynierska
- kod_zrodlowy/arduino - kod źródłowy wgrany na mikrokontroler Arduino UNO na stworzonym prototypie
- kod_zrodlowy/esp32 - kod źródłowy wgrany na mikrokontroler ESP32-CAM na stworzonym prototypie
- testy - wszystkie zebrane dane testowe oraz skrypty użyte do ich zbierania i przetwarzania

## Wymagania

### Sprzęt
Działający prototyp opisany w pracy (plik PDF).

### Oprogramowania
- Arduino IDE 2.3.10,
- pakiet płytek `esp32` (Espressif Systems),
- biblioteki:
  - `LiquidCrystal_I2C`,
  - `WebSockets` (Marcus Sattler),
  - inne biblioteki wbudowane w Arduino IDE lub z pakietem płytek,
- do analizy wyników testów: Python3 z pakietami:
  - `numpy`,
  - `pandas`,
  - `matplotlib`,
  - `pillow`.

## Instalacja
1. Zainstaluj Arduino IDE.
2. W menedżerze płytek zainstaluj pakiet `esp32`.
3. W menedżerze bibliotek zainstaluj biblioteki `LiquidCrystal_I2C` i `WebSockets`.
4. **Arduino UNO**
  - otwórz `kod_zrodlowy/arduino/arduino.ino`,
  - wybierz płytkę *Arduino UNO* i odpowiedni port,
  - odłącz przewody z pinów D0 i D1 płytki,
  - wgraj program,
  - podłącz przewody z powrotem.
5. **ESP32-CAM**
  - otwórz `kod_zrodlowy/esp32/esp32.ino`,
  - wybierz płytkę *AI Thinker ESP32-CAM*,
  - jeżeli korzystasz z nakładki ESP32-CAM-MB (sugerowane), odłącz wszystkie podłączone przewody i podłącz nakładkę,
  - wgraj program,
  - jeżeli korzystasz z nakładki ESP32-CAM-MB, odłącz nakładkę i podłącz z powrotem wszystkie przewody.

## Uruchomienie

1. Postaw pojazd na prostej powierzchni i włącz zasilanie. **Nie ruszaj pojazdu podczas kalibracji żyroskopu**.
2. Gdy na wyświetlaczu pojawi się `CONNECT ON YOUR DEVICE`, połącz się z siecią Wi-Fi:
  - SSID: `AUTKO`,
  - hasło: `password`.
3. Otwórz w przeglądarce `http://192.168.4.1:81/`. Poczekaj na połączenie (*połączono* w interfejsie w przeglądarce i `CONNECTED` na wyświetlaczu).
4. Pełna instrukcja korzystania z interfejsu znajduje się w dodatku H do pracy (plik PDF).

## Przeprowadzenie i analiza wyników testów

Opis badań i omówienie wyników znajduje się w rozdziale 8 pracy (plik PDF). Folder `testy` zawiera:
- `collectData.js` - skrypt do konsoli przeglądarki zapisujący komunikację z pojazdem do pliku CSV,
- `analyzeData.py` - analiza testów S3, D1, K1 i T1,
- `analyze_M1.py` - analiza testu mapowania M1,
- `analyze_map.py` - funkcje wczytywania mapy i geometrii pokoju (używane przez `analyze_M1.py`); można go też uruchomić samodzielnie dla jednej mapy,
- `dane/` - zebrane dane: logi `S3.csv`, `D1.csv`, `K1.csv`, `T1.csv`, opis przejazdów `przejazdy.csv` i mapy `mapy/*.png`,
- `wyniki/` - wygenerowane tabele i wykresy w formacie LaTeX oraz rysunek `M1_mapy.png`.

### Zbieranie danych
1. Połącz się z pojazdem i otwórz interfejs zgodnie z sekcją [Uruchomienie](#uruchomienie).
2. Otwórz konsolę przeglądarki (F12), wklej zawartość `testy/collectData.js` i zatwierdź.
3. Kliknij dowolny przycisk w interfejsie - w konsoli pojawi się `[log] gniazdo przechwycone`. Od tej chwili zapisywane są wszystkie wysłane (`TX`) i odebrane (`RX`) wiadomości.
4. Każdą próbę oznacz w logu znacznikiem wpisanym w konsoli, np. `logMark("D1 1m #1")` przed startem i `logMark("koniec")` po zatrzymaniu pojazdu.
5. Po zakończeniu serii zapisz log poleceniem `logSave("D1")` (pobierze się plik `D1.csv`). `logClear()` czyści log, `logCount()` zwraca liczbę zapisanych wierszy.

Plik CSV ma kolumny `t_ms;kier;linia` (czas od wklejenia skryptu [ms]; `TX`/`RX`/`MARK`; treść wiadomości). Skrypty analizy rozpoznają próby po treści znaczników:

| Test | Przebieg | Znaczniki |
|---|---|---|
| S3 - szerokość wiązki sonaru | obiekt ustawiony 1 m na wprost pojazdu, serwomechanizm przemiata sonar w zakresie kątów | `S3` na początku każdej serii |
| D1 - przejechana odległość | przejazd na wprost i zatrzymanie przy znaczniku na podłodze (1 m i 2 m, po 5 prób) | `D1 1m #1` ... `koniec` |
| K1 - kurs | obrót o zadany kąt (+90°, -90°, +360°, -360°, po 5 prób), pojazd korygowany do znaczników na podłodze | `K1 +90 #1` ... `koniec`; przy powtórzonej etykiecie liczy się ostatnia próba |
| T1 - trasa zamknięta | przejazd po kwadracie 1 × 1 m zgodnie (CW) i przeciwnie (CCW) do ruchu wskazówek zegara | `T1 CW ...` / `T1 CCW ...` ... `koniec` (znaczniki ze słowem `róg` są pomijane) |
| M1 - mapowanie | autonomiczny przejazd w pokoju w kształcie litery L (ściany 143, 90, 80, 50, 63 i 140 cm) | bez logu - mapa zapisana przyciskiem *Zapisz PNG* w zakładce mapowanie |

Wartości mierzone ręcznie wpisuje się do skryptów lub plików danych:
- T1 - różnicę pozy rzeczywistej i zgłoszonej przez pojazd na końcu przejazdu (dx [cm], dy [cm], dθ [°]) w słowniku `T1_ROZNICE` w `analyzeData.py`,
- M1 - w `dane/przejazdy.csv` położenie i kurs startowy w układzie pokoju (`start_x_cm`, `start_y_cm`, `kurs_startu_st`), pozę końcową zgłoszoną przez pojazd (`poza_zgl_*`), położenie zmierzone taśmą (`rz_x_cm`, `rz_y_cm`) i ścieżkę do mapy (`plik_mapy`).

Pozostałe parametry analizy (np. odległość obiektu w S3, tolerancja wykrycia, bok kwadratu w T1, próg zajętości komórki w M1) znajdują się na początku każdego skryptu.

### Analiza wyników
Polecenia należy wykonać w folderze `testy`:

```bash
python3 analyzeData.py
```

```bash
python3 analyze_M1.py
```

- `analyzeData.py` wypisuje w konsoli wyniki pośrednie (np. wyniki poszczególnych przejazdów) i zapisuje do folderu `wyniki` pliki `tab_8-*.tex` (tabele) oraz `fig_8-*.tex` (wykresy pgfplots).
- `analyze_M1.py` zapisuje do folderu `wyniki` tabelę `M1_tabela.tex` i rysunek `M1_mapy.png` (mapy nałożone na rzeczywisty obrys pokoju).
- Oba skrypty domyślnie czytają dane z `dane/` i zapisują wyniki do `wyniki/` (istniejące pliki są nadpisywane). Inne foldery można podać opcjami `--dane <folder>` i `--wyniki <folder>`.
- Pojedynczą mapę można przeanalizować poleceniem `python3 analyze_map.py dane/mapy/<plik>.png --start 60 45 --kurs 0` - skrypt wypisuje zgodność mapy ze ścianami pokoju przed i po dopasowaniu oraz zapisuje rysunek `<plik>_analiza.png` obok pliku mapy (inną ścieżkę można podać opcją `--wynik`).

## Autor
Błażej Pawluk