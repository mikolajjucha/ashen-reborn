# Predykcja myszy i pomiar L00

## Kalibracja

Oba archiwalne `config-before.cfg` w kopii RB_HOST
(`play_20261231_083810_1068469`, `play_20261231_091242_1099457`)
zawierają `sensitivity 3.01`, `m_yaw 0.022`, `m_pitch 0.022`,
`m_customaccel 0` i `m_filter 1`. `Bridge/play.cfg` nie nadpisuje tych
wartości. `Ashen02.cpp` zaokrągla osie UE przez `FMath::RoundToInt`,
odwraca Y i przesyła dwie liczby całkowite. `Bridge/controls.py` przekazuje
je do XTest. Wine ma w rejestrze `MouseSpeed=1`, progi 6 i 10,
co samo w sobie nie mówi, którą ścieżkę wejścia bierze klient.

Nominalne przeliczenie jednej jednostki **zaakceptowanej przez klienta**
to `3.01 × 0.022 = 0.06622°`. Profil CPU i łata używają Source
`yaw = -0.06622 × DX`, `pitch = +0.06622 × DY` i roboczych limitów
±89°. W logach najwyższy zaobserwowany pitch to 89,0° i 87,1°.
Archiwa podają kąt z rozdzielczością 0,1° i nie zapisują delt wejścia.
Znaki, filtr, transformacja XTest/Wine, wartości graniczne po obu stronach
i aktualne wartości CVAR wymagają pomiaru na żywo. Do kalibracji
zapisać aktualne CVAR i odizolowane ruchy po jednej osi, w obu kierunkach
i przy kilku amplitudach, sumując zmianę aż do ustalenia kąta.
Sprawdzić również ruch przy górnym/dolnym ograniczeniu i odbicie od niego.

## Powiązanie z kątem gry

`record.py` bierze kąt z konsolowego `getpos` i datuje odczyt linii.
W kampanii kolejne AR04 mogą przenosić ten sam kąt z tej samej linii.
Echo z `controls.py` potwierdzałoby odbiór lub oddanie do XTest,
a Source może tę deltę odfiltrować, opóźnić albo zignorować. Sam czas
i kąt nie rozróżniają wszystkich przypadków, np. zgubionego pakietu,
pary przeciwnych ruchów i kilku ruchów na granicy pitch.

Rdzeń dopasowuje wyłącznie jednoznaczny prefiks kolejki do **nowej**
obserwacji, z zawijaniem yaw i tolerancją 0,11°. Po 220 ms bez
potwierdzenia usuwa kolejkę, wygasza korektę przez 65 ms i wznawia
predykcję dopiero przy zaobserwowanym ruchu Source. Budżet predykcji to
40°. Zmiana źródła lub rozjazd 55° wymusza powrót do kąta Source.
To ogranicza skutki utraty, ale nie gwarantuje prawidłowego rozliczenia
lub małego błędu podczas szybkich obrotów. Do niezawodnego rozliczenia
potrzeba znaczników z miejsca, w którym **klient Source faktycznie
zużywa ruch**, powiązanych z próbką kąta i epoką. Wtedy znacznik musi
być powtarzalny w kolejnych próbkach i odróżniać zastosowane wejście
od odrzuconych ID. Dotychczasowy strumień tego nie dostarcza.

## Podpięcie właściciela

Łata C++ przekazana obok kopii kompilacyjnej w `/tmp` pokazuje podpięcie
w `SendPlayInput`, odbiorze AR04 i przed `TickRig`. Delta trafia do
predyktora dopiero po udanym lokalnym `SendTo`. Najpierw działa
dotychczasowe rysowanie z surowym kątem, potem korekta kamery i
odtworzenie macierzy starszych dłoni względem tej kamery. `TickRig`
otrzymuje ten sam transform dla szkieletu dłoni, broni, ciała i ramion
przy wspinaniu. Surowe pozycje, roll i wartości rozgrywki pochodzą z Source.

Po `campaign.encode_live` w `Bridge/record.py`, bezpośrednio przed
`s.sendto` w gałęzi AR04, dołączyć poniższy sufiks dla sesji ręcznej.
Pole czasu zachowuje stempel **linii getpos**, również gdy AR04 ją
powtarza. Bit 0 to potwierdzone `can_look` **oraz** zweryfikowany profil
kalibracji. Domyślne zero pozwala zebrać pomiar bez predykcji.

```python
if controls and manual:
    packet += struct.pack('<4sQI', b'LK01', last[0], 0)
```

Dopóki Source nie udostępnia wiarygodnego stanu sterowania, pozostawić
bit 0 wyzerowany. Producent musi go zerować dla śmierci, menu,
ekwipunku, filmów, pauzy, odłączonej kamery, wczytywania oraz każdej
nieznanej próbki. C++ dodatkowo sprawdza fokus/świeżość, sygnały
sceny, pauzy i wczytywania oraz czyści stan po zmianie generacji/mapy.
`RB_LOOK_PROBE=0` wyłącza korektę i pomiar. Rozszerzenie stosować razem z
łatą odbiornika, ponieważ wcześniejszy dekoder odrzuca ten sufiks.

W następnym ręcznym przebiegu, podczas normalnego sterowania, zatrzymać
mysz na co najmniej 300 ms, następnie ruszyć nią wyraźnie po jednej osi.
`report` dostanie `LOOK mouse_to_source_getpos_ms=…`. To odstęp
od wysłania pierwszej delty do odczytu pierwszego zgodnego ruchu kąta
w konsoli (próg 0,20°). Zawiera próbkowanie getpos i dostarczenie linii,
więc jest estymatą drogi do obserwacji kąta, z filtrem kierunku.
Skrypt nie zmienia formatu `timing.csv`.

## Odbiór syntetyczny

```sh
c++ -std=c++17 -Wall -Wextra -Werror -pedantic Tests/look_cpu.cpp -o /tmp/ashen-look-cpu
/tmp/ashen-look-cpu
```

Dla opóźnień wejścia 30–180 ms, 5% strat delt i 5% strat próbek kąta
maksimum względem idealnego kąta lokalnego to 62,04°, względem
bieżącego Source 60,65°. Powrót w granicę kwantyzacji (0,08°) nastąpił
148 ms od ostatniego impulsu i 283 ms od początku ignorowania myszy.
Duży błąd w stresie oznacza, że ten wariant jest prototypem do pomiaru.
