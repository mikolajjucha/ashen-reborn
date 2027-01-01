# The Second Coming • plan

**Bieżąca wersja: 0.4.0-beta.1** · Linux · Unreal Engine 5.9 · wymaga własnej kopii gry

Zaczęło się od rysowania gry w UE5, gdy oryginał (silnik Source) działał ukryty pod spodem. Teraz przenosimy do UE kolejne części samej gry, aż ukryty oryginał przestanie być potrzebny. Gra ma zostać grywalna po każdym kroku, a każda przeniesiona część ma wyłącznik, który oddaje ją z powrotem oryginałowi.

## Co już za nami

| Wersja | Co doszło |
|---|---|
| 0.2 | Prolog (`L00`) w UE5: obraz, sterowanie, walka, postacie z oryginalnymi animacjami, menu, filmy, wczytywanie |
| 0.3 | Wszystkie 32 mapy kampanii przetworzone, nowe światło, wypukłe mury i dachy, drzewa, trawa, język polski. Prolog i pierwsze rozdziały (`L01_A`–`L02_B2`) przegrane bez awarii |
| **0.4** (teraz) | Pierwsze części gry liczone w UE, patrz niżej |

## Co liczy UE, a co oryginał

| Część gry | Stan w 0.4.0-beta.1 |
|---|---|
| Obraz, światło, menu, filmy | UE |
| Ekran ekwipunku i umiejętności | UE, polecenia wykonuje oryginał |
| Rozpad przedmiotów, odłamki, pływanie i tonięcie | UE |
| Ciała po śmierci | UE dokańcza ruch, gdy oryginał je puszcza |
| Dźwięk gry | gotowy w UE, domyślnie wyłączony (`RB_UE_SOUND=1`) |
| Rzucane i pchane przedmioty | gotowe w UE, domyślnie wyłączone (`RB_UE_PROPS=1`), czekają na próby w grze |
| Ruch gracza i kamera | UE liczy obok i porównuje (`RB_UE_MOVE=1`) |
| Drzwi, mechanizmy, skrypty map | UE liczy obok i porównuje (`RB_UE_LOGIC=1`); na nagraniach zgodne 99% zdarzeń w `L00` i 96% w `L01_A` |
| Zapis gry, obrażenia, zaklęcia, przeciwnicy, sceny | oryginał |

## Co dalej

| Wersja | Cel | Kiedy uznajemy za zrobione |
|---|---|---|
| 0.4.0 | Ekwipunek, przedmioty i dźwięk w UE na stałe | Gra od nowej gry do `L02_B2` z włączonym dźwiękiem i przedmiotami w UE: bez awarii, podwójnych obrażeń i zepsutych zapisów |
| 0.5 | Ruch gracza, kamera, drzwi i kraty w UE | Postać i drzwi poruszają się płynnie, także gdy oryginał się przycina; skoki, drabiny, liny i windy działają jak w grze |
| 0.6 | Skrypty map i zapis gry w UE | Autozapis nie zatrzymuje gry; zapis da się wczytać po ponownym uruchomieniu na każdej mapie |
| 0.7 | Walka, obrażenia i zaklęcia w UE | Co najmniej 95% trafień z nagrań różni się od oryginału najwyżej o 1 punkt zdrowia |
| 0.8 | Przeciwnicy, sceny i dialogi w UE | Rozdział przechodzi się bez uruchamiania oryginału |
| 0.9 | Cała kampania | Wszystkie 32 mapy przegrane od początku do końca, bez blokad |
| 1.0 | Wydanie | Prosty instalator, który przetwarza dane z własnej kopii gry |

Kolejność od 0.5 może się zmienić, jeśli próby pokażą, że coś lepiej zrobić wcześniej. Dat nie podajemy.

## Równolegle: wygląd

- Zaokrąglone i wykruszone krawędzie zamiast ostrych, prostych rogów
- Nowe skały i klify na kolejnych mapach (gotowe w `L01_A`)
- Modelowany bruk i ziemia poza pierwszym rozdziałem
- Strzecha, balisty i postacie z większą liczbą szczegółów
- Styl ma zostać taki jak w oryginale

## Znane problemy

- Ukryty oryginał potrafi na chwilę stanąć i przyciąć grę. To znika stopniowo, w miarę jak kolejne części przechodzą do UE.
- Mapy po `L02_B2` sprawdzono tylko na nieruchomych kadrach.
- Pierwsze uruchomienie po zmianach trwa długo, bo gra przygotowuje tekstury i shadery.

## Zasady

1. Najpierw UE liczy obok oryginału i porównujemy wyniki, dopiero potem przejmuje daną część.
2. Rozwiązania mają działać na wszystkich mapach, nie tylko na jednej.
3. Zabezpieczeń gry nie łamiemy. Gdzie kod jest zamknięty, odtwarzamy zachowanie na podstawie pomiarów.
4. W repozytorium jest tylko kod. Pliki gry zostają na komputerze gracza.
