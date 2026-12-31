# Ashen Reborn • droga do 0.3

**Bieżąca wersja 0.2.0-beta.2** · Linux · UE5 · lokalna kopia RB_HOST

Celem 0.2 jest przejście całego L00 z obrazem i sterowaniem w UE5. Dla 0.3 przyjmujemy roboczo ciągłą grę od początku prologu do pierwszego grywalnego punktu kontrolnego L01_A, z możliwością wczytania tego punktu po ponownym uruchomieniu. Zakres nie obejmuje reszty kampanii. Numery zmieniamy po sprawdzeniu warunków poniżej.

## Kolejność i kryteria odbioru

| Etap | Praca | Co musi zadziałać |
|---|---|---|
| 0.2.0-alpha.1 | Arena r96guards, kamera, sterowanie, krata, deski, kolce i beczki | Powtórka 601 próbek, 12 kadrów Full HD, test ruchu, pauzy i F9. Po wczytaniu zgadzają się pozycje i klasy 17 obiektów. |
| 0.2.0-alpha.2 | Walka na arenie, położenie stóp, obiekty i czytelność obrazu | Sprawdzić LPM, blok, kopnięcie, przerwanie akcji i ponowne wczytanie. Utrwalić fazy ciosu w UE5. Porównać 12 ujęć w 4K. Sprawdzić bramę, przeszkody i kontakt z podłożem podczas ruchu. |
| 0.2.0-alpha.3 | Dane animacji, broń, głowa, obsługa wielu NPC | Powiązać aktora z identyfikatorem i numerem seryjnym encji. Potwierdzić sekwencję, fazę i broń danymi z Source. Sprawdzić ruch dwóch NPC, zniknięcie, ponowne użycie ID i wczytanie zapisu. Brak danych musi być widoczny w raporcie. |
| 0.2.0-beta.1 | Cała trasa L00 | Przejść od startu przez kryptę, arenę i końcówkę prologu do zmiany mapy bez ręcznego przełączania okien. Zweryfikować drzwi, pułapki, interakcje, światło, efekty, komunikaty celu, pauzę, śmierć i wczytanie. |
| 0.2.0-beta.2 | Menu z poziomem trudności, wstęp i filmy, ekwipunek i zaklęcia w UE, podpowiedzi użycia, rozbijanie na oryginalne części, światło L00 i wnętrz L01_A | Ręczna gra od nowej gry przez L00 w głąb L01_A bez zatrzymania; bez wycofania poprawek z tej wersji |
| 0.2.0 | Stabilny prolog | Dwa pełne przejścia L00, w tym jedno po ponownym uruchomieniu. Zachować pomiary i porównania 4K. Usunąć błędy blokujące przejście, utratę sterowania, osierocone procesy i nieprawidłowe przywracanie plików kopii. |
| 0.3.0-alpha.1 | Obsługa wielu map | Rozdzielić indeksy i współrzędne według mapy. Przy zmianie poziomu usunąć aktorów L00, odrzucić stare próbki, załadować lokalne zasoby wejścia L01_A i odzyskać kontrolę nad kamerą. |
| 0.3.0-beta.1 | Pierwszy odcinek L01_A | Przejść z L00 do pierwszego punktu kontrolnego L01_A. Zweryfikować kierunek wejścia, NPC, interakcje, widoczność broni i powrót z zapisu. Wskazać dokładny punkt końcowy po rozpoznaniu mapy. |
| 0.3.0 | Odbiór trasy | Powtórzyć trasę po czystym starcie oraz odtworzyć zapis z obu stron przejścia. Porównać te same kadry i czasy z 0.2. Udokumentować znane ograniczenia i procedurę lokalnego uruchomienia. |

## Jak sprawdzamy postęp

1. **Dane.** Po zmianach kanału wykonać `./ashen packets`, `./ashen check` i test. Porównać rozmiary, kolejność i znaczenie pól. Zachować odczyt starych powtórek albo dostarczyć lokalną migrację. Nową grupę modeli importować osobno.
2. **Obraz.** Po C++ wykonać `./ashen build` i `./ashen test`. Porównać `./ashen shots` i `./ashen shots 4k` dla tych samych numerów próbek. Kontrolować położenie kamery, sylwetki, dłonie, penetrację podłoża, zasłanianie celu, brak materiałów i błędy w logu. Kadry areny z Source mają 1920 × 1080. Nie traktować ich powiększenia jako materiału źródłowego 4K.
3. **Sterowanie.** `./ashen playcheck` działa na wirtualnych ekranach. Weryfikacja ręczna w `./ashen play` obejmuje też utratę fokusu, dłuższą pauzę, powtarzanie ataków, śmierć i powrót do gry. Sprawdzić dane przychodzące z symulacji niezależnie od wysłania klawisza.
4. **Przejście.** Najpierw zbadać zawartość lokalnych zapisów r96chapter, r96film, r96upper, r96guards i r96end. Zanotować rzeczywistą mapę, pozycję, aktywnych aktorów i dostępne sterowanie. Prób z osobnych zapisów nie sumować jako ciągłego przejścia.
5. **Wydajność.** Przy tych samych ustawieniach porównać sam renderer i obie aplikacje razem. Zapisać rozdzielczość każdego procesu, czas klatki, zużycie pamięci GPU, liczbę próbek i opóźnienie p50/p95. Oddzielić drogę klawisz → reakcja Source od RB01 → gotowy bufor UE. Pomiar do bufora nie obejmuje wyświetlacza.
6. **Odtwarzalność.** Raport w `Docs/STATUS.md`, lokalne dane i logi w ignorowanych katalogach. Testy Source wyłącznie w oznaczonym RB_HOST, bez zmian instalacji Steam. Przed testami GPU zwolnić pamięć po własnych zadaniach lokalnego modelu.

## Otwarte zależności

- RB01 przekazuje położenie i kąty bryły kolizyjnej. W obecnym nagraniu kąty strażnika są zerowe. Klip z lokalnych danych odtwarzany po wejściu użytkownika nie potwierdza stanu szkieletu, trafienia ani poprawnej fazy animacji po stronie gry.
- Odbiornik obsługuje L00. Do momentu obsługi wielu map sprawdzać, czy po wyjściu poza L00 renderer sygnalizuje brak danych i nie pokazuje nieaktualnego obrazu jako działającej gry.
- Przed użyciem kolejnego zapisu potwierdzić mapę i obiekty. Te same numery encji mogą wskazywać inne obiekty.
