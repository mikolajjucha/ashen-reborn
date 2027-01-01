# Stan projektu

**Dark Messiah of Might and Magic — The Second Coming 0.4.0-beta.1** (dawniej Ashen Reborn) • Linux x86_64 • RTX 4080 • UE 5.9.0

Działa renderer C++ w trybie UnrealEditor -game. Brakuje samodzielnej dystrybucji. Source nadal wykonuje symulację, fizykę i AI oraz renderuje własny obraz. Powtórka nie wymaga działającego Source.

## Wersja 0.4.0-beta.1 (1 stycznia 2027)

Nowa nazwa i pierwsze części gry liczone w UE. Całość się kompiluje, ale większości nowości nie sprawdzono jeszcze w ręcznej grze.

- Ekran ekwipunku i umiejętności rysuje UE, polecenia wykonuje Source (`RB_UI_SHEET=0` przywraca poprzedni). Krótka próba w grze przeszła: zakup umiejętności, użycie przedmiotu, pas i przeciąganie.
- Rozpad przedmiotów, odłamki i ich pływanie liczy UE. Ruch ciał UE dokańcza, gdy Source je puszcza.
- Domyślnie wyłączone: dźwięk w UE (`RB_UE_SOUND=1`) oraz rzucane i pchane przedmioty (`RB_UE_PROPS=1`).
- Tylko liczone obok i porównywane: ruch gracza (`RB_UE_MOVE=1`) i logika map (`RB_UE_LOGIC=1`).
- Poprawione: scena z Phenrigiem, postacie przenikające przez kamerę w scenkach, zbyt jasne widzenie w ciemności.

Podział na części UE i Source: `Docs/ROADMAP.md`.

## Wersja 0.3.0-beta.1 (1 stycznia 2027)

- Ręczna gra użytkownika od nowej gry w L00 do L01_A, z zapisem na L01_A, bez awarii. Wcześniej tego dnia, przed zmianą światła i ziemi, trasa L00 → L01_A → L02_A → L02_B1 → L02_B2, także bez awarii.
- Czas klatki UE w tej grze: mediana 11,2 ms w L00 i 11,4 ms w L01_A, 99. percentyl ok. 18 ms. Nowe światło nie podniosło mediany.
- Ukryty Source staje na ponad 50 ms ok. 12 razy na minutę w L00 i 19 razy w L01_A. To najważniejszy znany problem.
- Pozostałe mapy sprawdzono tylko na nieruchomych kadrach, a L07_A i L12_B nie widziano jeszcze z nowym światłem.

Poniżej starsze wyniki, zachowane dla porównania.

## Dane i obraz

- 13 410 powierzchni świata z BSP, w tym 247 fragmentów terenu. Konwerter wygenerował 49 811 trójkątów w 61 częściach. Pominął 89 powierzchni ukrytych i jedną zdegenerowaną.
- 459 statycznych instancji z 85 modeli, pominięto pięć elementów efektów. 11 materiałów świata z mapami PBR. 108 świateł przybliżonych punktowo oraz 18 dodatkowych. Włączone programowe Lumen GI i odbicia. Po zmianie jednostek na kandele zniknęło nadmierne zaciemnienie.
- 123 pozy rąk z mieczem oraz strażnika, w tym 25 faz ciosu. Kamera z getpos, poziome FOV UE 101,4° przy 16:9. Pozy zależą od ruchu, pozycji i znaczników scenariusza lub numeru próbki. Próba dotyczy jednego strażnika.
- Trzy ujęcia krypty wykorzystują zapisane współrzędne. Dziewięć ujęć areny pochodzi z powtórki. Zdjęcia referencyjne z gry to wcześniejsze nagrania. Pozycje kamer są zbliżone, fazy animacji mogą się różnić. Nie zweryfikowano wszystkich pomieszczeń ani całej trasy.

## Dwie próby na żywo przed przeniesieniem

UE działał w 1920 × 1080. Gra wystartowała z r96guards bez Remix, z sv_cheats 0. Obie próby zakończyły się kodem gry 0. Przy wielu pakietach w jednej klatce UE wybiera najnowszy.

| Source | Odebrano | Zastosowano | Mediana | 95. percentyl |
|---|---:|---:|---:|---:|
| 800 × 600 | 551 | 477 | 27,1 ms | 32,7 ms |
| 1280 × 720 | 554 | 472 | 27,2 ms | 35,6 ms |

Pomiar od odbioru RB01 w lokalnym procesie Python do zdarzenia OnBackBufferReadyToPresent w UE. Nie obejmuje drogi od wejścia użytkownika do odbiornika, czasu skanowania monitora ani odświeżenia getpos. Jedna próba na wariant nie wystarcza do oceny poprawy wydajności. Surowe wyniki są w Private/small.csv i Private/normal.csv.

Po przeniesieniu sprawdzono 244 zasoby siatek oraz zgodność danych po ponownym wygenerowaniu pakietów. Test powtórki odczytał 601 próbek, zastosował 451 i zarejestrował 451 przygotowanych buforów. Liczba zależy od tempa pracy komputera. Po reorganizacji nie przetestowano jeszcze ponownego importu ani pełnego przebiegu live.

## Weryfikacja UE5 z 30 grudnia 2026

Po kompilacji modułu polecenie `./ashen materials` sprawdziło 22 materiały i zapisało brakujące flagi Nanite bez ponownego importu. Drugie uruchomienie pozostawiło pliki bez zmian. Projekt korzysta z klas EnhancedPlayerInput i EnhancedInputComponent.

W powtórce i galerii nie wystąpiło żadne z 21 ostrzeżeń o brakującej fladze Nanite ani żaden z dwóch błędów EnhancedInput z wcześniejszej powtórki. UE odebrał 601 próbek, zastosował 450 i przygotował 450 buforów. Porównanie 12 ujęć 1920 × 1080 z wcześniejszymi kadrami UE nie wykazało zmian kadrowania. Przed korektą pozycji broni ręce zasłaniały strażnika w ujęciu „Blok”. Późniejsze testy sterowania opisano poniżej. Pełna trasa L00 pozostaje do sprawdzenia.

## Kamera, blok i obrót strażnika

- Przeliczenie 85° dla 4:3 na 16:9 z zachowaniem pionowego pola widzenia daje 101,4°. W ujęciach 562 i 604 średnie poziome odchylenie środków dwóch jasnych lamp od referencji Source spadło z ok. 55 px do mniej niż 1 px przy szerokości 1920 px. To wynik dla czterech punktów użytych do kalibracji.
- Korekta całej pozy ArmsBlock w układzie kamery odsłoniła strażnika w kadrze 294. Pozycja miecza przy kopnięciu nadal odbiega od referencji.
- W pozach BodyGuard stopy wskazują lokalne +X, w BodyHit i BodyFall +Y. Korekta obrotu tych dwóch grup usuwa skok o 90° przy trafieniu. Wszystkie 669 odczytów kątów kolizji strażnika w RB01 są zerowe. Kierunek ciała na arenie pozostaje stałym przybliżeniem, a kierunek głowy zależy od gotowej pozy.
- W kadrze 294 punkt odniesienia stóp leży 23,15 cm nad płaszczyzną BSP. W tym miejscu podłogę pokrywa osobna siatka stosu kości (Detail035). Gdy gracz dochodzi do strażnika, jego pozycja kolizji w RB01 również podnosi się o około 23 cm. Pozostawiono wysokość z Source.
- Po kompilacji porównano 12 kadrów Full HD, zachowując oryginalne referencje. Powtórka odebrała 601 próbek, zastosowała 453 i przygotowała 453 bufory. Nie wykonywano importu ani testu live.

## Krata, deski i kolce w 0.2.0-alpha.1

Selektywny import Fittings dodał 4 modele UE. Scena ma 248 modeli, 534 stałe instancje, 3 obiekty sterowane z nagrania oraz 98 póz. Osiem zestawów kolców i sześć beczek zachowuje pozycje z nagrania. Pozycje tych obiektów nie zmieniały się w 601 próbkach z kamerą. Za kolizje nadal odpowiada Source.

64-bajtowy AR02 jest używany w archiwach i automatycznym live bez controls. W trybach `./ashen play` i `./ashen playcheck` Bridge wysyła AR03 na UDP 28019: 68 + 24*n bajtów dla 0–8 najbliższych `npc_necro_guard`; każdy rekord zawiera ID i serial. Pierwsze 64 bajty AR03 odpowiadają nagłówkowi AR02 poza magic, co zachowuje zgodność odbiornika. W AR02 pole Flags zawiera widoczność strażnika (bit 0), ukrycie rąk (bit 1), obecność desek 98 i 99 (bity 2 i 3) i kraty 326 (bit 4). Bity 8–15 kodują podniesienie kraty w jednostkach Source od 0 do 184 względem Z = −414. Identyfikatory dotyczą nagranego scenariusza L00.

Test porównał dane z RB01 dla 601 próbek. Krata przyjęła 22 wysokości, a deski zniknęły w próbkach 455 i 471. Powtórka zastosowała 451 próbek i przygotowała 451 buforów. Porównano 12 dotychczasowych kadrów i dodatkowe widoki z nieruchomej kamery. Dane odniesienia pozostały bez zmian.

## Sterowanie i ponowne wczytywanie areny

W trybie `./ashen play` aktywne okno UE5 wysyła stan przycisków i ruch myszy w pakietach IN01 na localhost UDP 28020. Proces pomocniczy kieruje zdarzenia do osobnego ekranu Gamescope kopii RB_HOST. Po utracie fokusu przekazywany jest stan neutralny. Przy braku pakietów przez 300 ms proces zwalnia trzymane przyciski. Zwalnia je także przy zamknięciu połączenia i obsłużonym wyjściu z pętli na skutek wyjątku.

Pierwsza sesja ręczna zakończyła się przez USER_EXIT. UE odebrał 2004 próbki i zastosował 1704. Mediana od odbioru RB01 do zdarzenia przygotowania bufora wyniosła 26,1 ms, a 95. percentyl 36,3 ms. Pomiar nie obejmuje pełnej drogi od fizycznego ruchu myszy do obrazu na monitorze.

`./ashen playcheck` uruchamia UE5 i Source na oddzielnych wirtualnych ekranach. Test podaje klawisze do UE5, sprawdza ruch gracza w RB01, zatrzymanie i wznowienie symulacji po P oraz powrót na początek areny po F9. Po zmianie numeru seryjnego gracza weryfikuje pozycję kamery i zgodność identyfikatorów, klas i pozycji 17 elementów z moving.json. Pełny zestaw asercji dotyczących areny obowiązuje dla r96guards.

Po F9 log gry potrafił zwrócić stary odczyt getpos dla nowej instancji gracza. Odbiornik czeka na pozycję oczu w górnej części bryły kolizyjnej stojącego gracza. Ograniczenie obowiązuje przy starcie i po wczytaniu gry w r96guards, r96upper i r96end. Kamera filmowa w r96film jest oddzielona od gracza.

W pięciu nagraniach po F9 zarejestrowano łącznie 1813 próbek z kamerą. Nagłówki AR03 były zgodne z AR02 poza magic. W każdym nagraniu ID strażnika pozostało takie samo, a serial zmienił się po wczytaniu. Jednocześnie obserwowano jednego strażnika. Nie potwierdzono wielu NPC w grze, synchronizacji pełnego szkieletu ani całej trasy.

Testy lokalne pakietów uruchamia się poleceniami `python3 Tests/guards.py`, `python3 Tests/relay.py` i `python3 Tests/npcs.py --self-test`. `python3 Tests/guards_live.py` sprawdza UDP i odbiornik bez UE ani Source; nie jest testem integracyjnym gry. Dla analizy wyników po `source .local.sh` i `export RB_HOST` użyj `python3 Tests/results.py Runs/verify_…`.

## Kontakt stóp z podłożem

`python3 Tests/feet.py` mierzy pionowy odstęp między wierzchołkami dolnych 5 cm każdego buta i najwyższym trójkątem stosu kości pod danym punktem. Wybiera instancję najbliższą strażnikowi spośród 16 kopii. W ujęciach 208, 294, 388 najgłębsze przecięcia wynoszą 1,8 i 2,6 cm, a przy trafieniu w ujęciu 451 wynoszą 1,5 i 1,9 cm. Po rozszerzeniu na 398 próbek przed oderwaniem od ziemi sprawdzono 23 różne położenia i pozy. W próbkach 465–466 odległość od kości rośnie do 5,7 i 6,0 cm. To znane odchylenie w trakcie odrzutu wymaga porównania z animacją Source. Test regresji oznacza te próbki osobno. Mierzy geometrię GLB przed obróbką w UE5, nie kolizje silnika.

## Walka i obraz

- `./ashen strikes` dodało 25 póz krótkiego miecza z lokalnych klipów `anm_fastattack_sword_noshield_A` i `anm_fastattack_sword_noshield_end`. Pierwszy kadr powrotu pokrywa się z końcem uderzenia. Całość trwa 833 ms przy 30 kl./s. LPM rozpoczyna cios, blok i kopnięcie przerywają go. Wyzwalaczem jest zdarzenie wejścia w oknie UE5. To wciąż przybliżenie animacji gracza.
- `./ashen shots strike` wyrenderowało wszystkie 25 faz. W środku zamachu przedramię częściowo zasłania widok. Galeria 4K przeszła kontrolę 12 ujęć 3840 × 2160. Kadry porównano z wcześniejszymi ujęciami UE w Full HD. Do oceny końcowej pozostaje porównanie całej trasy z grą.
- Po ostatniej kompilacji powtórka odebrała 601 próbek, zastosowała 451 i przygotowała 451 buforów. Indeks ma 273 modele, 534 stałe instancje i 3 sterowane. Pliki powtórki i galerii pozostały identyczne bajtowo.
- Próba użycia PlayerInfoManager002 w kopii testowej zwróciła model gracza w polu broni i niewiarygodne maksimum zdrowia. Wycofano odczyt. Nie wprowadzono HUD na podstawie tych danych.

## Opóźnienie wejścia

Po `./ashen playcheck` na arenie uruchom `source .local.sh`, `export RB_HOST` i `python3 Tests/latency.py Runs/verify_…` z katalogiem podanym przez test. Znacznik czasu poprzedza wysłanie W przez XTest do okna UE. Próg ruchu to ponad jedna jednostka Source wzdłuż +Y. Czas bufora dotyczy pierwszej zastosowanej próbki z przesuniętą kamerą. Dwa pomiary przy UE 1600 × 900 i Source 1280 × 720 dały odpowiednio 110,4 i 96,0 ms do ruchu gracza w RB01 oraz 154,7 i 159,6 ms do bufora. W drugiej próbie przed pauzą mediana od RB01 do bufora wyniosła 30,2 ms, p95 31,1 ms dla 276 klatek. Pomiar pomija fizyczną klawiaturę i wyświetlacz.

## Zapisy i zmiana mapy

`./ashen saves` sprawdza nagłówek JSAV w oznaczonej kopii. Poniżej pozycje kamery w jednostkach Source z oddzielnych uruchomień. W każdym obserwowano jednego `npc_necro_guard`. Jego numer różnił się między punktami, a kąty bryły kolizyjnej pozostawały zerowe.

| Zapis | Mapa | Kamera XYZ | ID strażnika w próbie |
|---|---|---|---|
| r96guards | L00 | 1412, 71, −345 | 1066 |
| r96upper | L00 | 1413, 2364, 102 | 1158 |
| r96end | L00 | 1659, 2777, 104 | 1157 |
| r96film | L00 | 2567, 2720, −5115 | 1154 |
| r96chapter | L01_A | Autod zapis po 61,46 s w verify_1798639837_478080; później utrata kamery | Brak odczytu |

Korytarz za schodami w r96end otrzymał dwa dodatkowe światła. Po oddaleniu kamery o ponad 110 jednostek od gracza renderer ukrywa ręce i broń. To przybliżenie dla scen filmowych. `Tests/relay.py` sprawdza reakcję na sygnał zmiany mapy z symulowanego logu, a także odrzucanie niepoprawnych pakietów i odczyt częściowo zapisanego wiersza F9. Pełne przejście L00 → L01_A w grze pozostaje otwarte.

W czterech oddzielnych sesjach `./ashen playcheck` potwierdzono ekran ładowania, obraz w UE5, pauzę, wznowienie oraz odtworzenie właściwego zapisu przez F9. UE zarejestrował kolejno 455, 180, 183 i 173 bufory. Każdy test zwrócił CHECK OK, każdy proces Source kod 0. Na arenie test rozpoznał 25 faz zamachu, jedną pozę bloku i 21 faz kopnięcia. Sprawdził też zamknięcie kraty i 17 obiektów po wczytaniu. W pozostałych punktach test porównuje pozycję gracza i rodzaj kamery. W scenie filmowej brakuje jeszcze odtworzenia aktorów i efektów.

## Weryfikacja strażników i autostartu MCP • 30 grudnia 2026

`./ashen playcheck` w `Runs/verify_1798636352_446001` sprawdził F9 dla gracza ID 1066, serial 194 → 195, atak, blok, kopnięcie, ruch i pauzę. UE odebrał 543 próbki, zastosował 461 i przygotował 461 buforów.

Syntetyczny test UE5 potwierdził dwa widoczne strażniki oraz próbki 0, 1, 2 i 8; przy 8 rekordach sprawdził podmianę ID 17 → 18 w tym samym slocie, odrzucenie złych pakietów i powrót do AR02. To test syntetyczny, nie potwierdzenie dwóch NPC w grze na żywo. Dwa kolejne `python3 Tests/guards_live.py` zakończyły się po 8 odebranych, zastosowanych i zbuforowanych pakietach każdy. `./ashen test` odebrał 601 próbek, zastosował 450 i przygotował 450 buforów.

W automatycznych uruchomieniach `-game` wyłączono autostart serwera MCP nadpisem procesu UE `-ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False`. Nie zmienia to konfiguracji użytkownika ani edytora. W sprawdzonych logach po poprawce nie było startu serwera MCP ani błędów lub ostrzeżeń Nanite i EnhancedInput.

## Próby L00 → L01_A • 30 grudnia 2026

To osobne próby, nie potwierdzają pełnego przejścia ani NPC w L01_A. `./ashen campaign new` po wstępie L00: ruch W 499 u (verify_1798639738_476878). r96film L00 → L01_A AR04, generacja 1 → 2 (verify_1798639409_473186): brak raportu zamknięcia Source i błędna pierwsza kamera. Osobny r96chapter (verify_1798639837_478080) zapisał autozapis po 61,46 s, później utracono kamerę. Po restarcie `./ashen campaign autosave` (verify_1798640094_481674): pozycja (360, −1885, −10), W −104 u, S +41 u w osi X, bez konia. Wersja pozostaje 0.2.0-alpha.1.

Udana powtórka `python3 Tests/campaign_play.py r96film` (sesja `verify_1798640269_484620`): w jednej sesji L00 z r96film → L01_A, po 127,754 s od wejścia właściwy autozapis, gracz (360, −1885, −10), W −104,2 u, S +41,47 u w X po zejściu z konia. Po restarcie autosave `verify_1798640604_487951` identyczny zapis sprawdzony `cmp`, ta sama pozycja i ruch. Obie sesje kod wyjścia Source 0, przywrócono pliki. To odcinek od końcówki L00. Brak pełnego przejścia, zbyt ciemna droga i brak NPC w UE w L01_A. Wersja bez zmian.

## Dowody trasy L00 • 30 grudnia 2026

Wcześniejsze próby z mieczem zakończyły się `FAIL` na podejściach: `Runs/verify_1798651035_600795` od startu L00 przed liną (10 144 bufory UE) oraz `Runs/verify_1798651263_603039` od autozapisu za łukiem po przecięciu liny C1 i rozbiciu przeszkody przez trumnę przed `npc_undead` (1679 buforów UE; w obu kod Source 0).

Sesja `Runs/verify_1798651352_604266` przeszła w jednej próbie od startu L00 bez `load` w 187,87 s do pierwszego kopnięcia nieumarłego w dół (`CHECK OK`, kod Source 0, UE: 12 527 odebranych, 10 957 zastosowanych i 10 957 buforów, 0 ostrzeżeń Nanite i błędów EnhancedInput). Raport i logi potwierdziły kolejno drzwi, kratę, deski, łańcuch, półkę, tunel, pobranie i wyposażenie miecza, przecięcie liny C1 (opad trumny o 86,1 u, trumna rozbija przeszkodę `tuto_cut_rope.func_breakable`), autozapis za przeszkodą oraz zrzucenie `npc_undead` (`id=7`, `serial=1016`) do dołu (`y = −874,2`, `z = −8,3`).

`CF01` pokazuje trumnę i uproszczoną linę przed przecięciem, a `UN01` statyczną pozę kalibracyjną `npc_undead`. Brakuje dobicia, dalszej areny i przejścia do `L01_A` w jednej próbie. Wersja 0.2.0-alpha.1 pozostaje bez zmian.

Próba `verify_1798652565_616575` (52,53 s) potwierdziła autozapis przed kopnięciem, dobicie i 4/4 silne ciosy (big slash training complete), a `prologue.json` kończy się na początku etapu adrenaliny. To nie jest pełne przejście.

Sesja `verify_1798654066_634340` przeszła od początku L00 do `arena_entry_done` w 268,59 s bez wczytywania, lecz test zakończył się `FAIL` z powodu pozycji startowej walki. Odrębny test z autozapisu `verify_1798654383_638162` potwierdził śmierć pierwszego strażnika po 21,67 s i pojawienie się następnego. Syntetyczny test UE `arena_gate_20261230_190712_633793_2ad2547c` potwierdził otwarcie i ponowne zamknięcie kraty. Brak pełnego przejścia L00. Wersja bez zmian.

Próba `verify_1798655548_652913` od autozapisu na wejściu do areny zaliczyła cztery cele, w tym łucznika, w 143,87 s oraz wyjście `door06` i `Give1SkillPoint` po 168,25 s. Łucznik ma zastępczą sylwetkę bez łuku. 9506 klatek, od przekaźnika do bufora obrazu mediana 29,75 ms i p95 38,13 ms, bez pomiaru pełnego opóźnienia. To test odcinka, brak pełnej trasy.

## Pomiary punktu 5 roadmapy • 30 grudnia 2026

UE5 1600 × 900, Gamescope 60 Hz. Sam renderer `test-20261230-210431-728250` (test z jednorazową zmianą rozdzielczości w pamięci, odtwarzanie 601 próbek): odstęp gotowych buforów n451 p50/p95 16,725/33,731 ms, apply→bufor n452 19,937/20,544 ms; całe GPU n59 mediana/maks. 5720/5926 MiB. Arena `playcheck` r96guards `verify_1798661124_729679` z Source 1280 × 720: odstęp n519 16,669/17,539 ms, apply→bufor n520 19,949/20,790 ms; GPU n108 6175/6523 MiB. W→pierwszy ruch RB01 127,1 ms, W→bufor ruchu kamery 171,2 ms, RB01→bufor przed pauzą n329 28,0/35,5 ms. Różne sceny i fazy, pojedyncza próba W, całe GPU co ok. 0,5 s, odstępy buforów nie mierzą bezpośrednio FPS, bez wyświetlacza; `--replay` w `Tests/render_metrics.py` pomija archiwalny zegar. To nie odbiór 0.3.

## Stan na 30 grudnia 2026

Według `Docs/HANDOFF.md` najdalszy ciągły odcinek od startu kończy się na platformie (`verify_1798659096_699103`). Osobno potwierdzono odcinek z platformy do zapisu L01_A (`verify_1798660139_713967`; timeout błędu zegara poprawionego na CPU i offline) oraz po restarcie L01_A ruch W/S OK (`verify_1798660606_718691`). Nowa próba `verify_1798663144_778864` od startu doszła do `arena_waves_done`, lecz zakończyła się `FAIL` na podejściu do wschodniej rampy; po niej kontrola hosta OK. Zmiana UE: wydzielony przydział NPC; syntetyczny test CPU slotów oraz build i test UE zaliczone. Kolejka 12 CPU i odzyskiwanie 30 CPU. Wersja pozostaje 0.2.0-alpha.1; to nie jest zaliczenie 0.3 ani ciągłe przejście L00 → L01_A.

## Ręczna gra użytkownika • 30 grudnia 2026

Użytkownik ręcznie w `./ashen l00` (sesja `play_20261230_234441_958777`, wg lokalnego podsumowania Glimmera) ukończył L00: 13 znaczników F7, bez wczytywania, odparł fale, opuścił arenę i przeszedł drzwi do kryształu; zaobserwowano L01_A w Source.
Brak potwierdzenia świeżego autozapisu L01_A i odzyskania sterowania w L01_A, więc to nie jest zaliczenie 0.3 ani ciągłe przejście L00 → L01_A według kryteriów odbioru. Najbliższy krok to wrażenia użytkownika z gry po poprawkach animacji, przenikania przez kamerę i materiałów; bez automatów.

> 31.12.2026: katalogi `Runs/verify_*` z prób bota zostały usunięte na prośbę użytkownika; wymienione wyżej identyfikatory są już tylko zapisem historycznym. Zostaje najnowsza kopia zapisów `verify_1798665638_900593-SAVE`.
