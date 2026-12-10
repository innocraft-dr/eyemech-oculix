# Kalibracja mechanizmu Oculix

Model serw podany przez użytkownika: MG90S. Zasilacz laboratoryjny ustawiony
na 5 V. Pierwotna mapa 0/3/6/9/12/15 pochodziła z oryginalnego programu.
Aktualne przypisania są zapisane przez operatora w profilu; nie zastępuj ich
mapą z programu źródłowego.

Po podłączeniu zasilania zgłoszono otwarcie jednego oka i odgłos obciążenia.
Wysłano do LU9685 polecenia wyłączenia PWM wszystkich 20 kanałów, wszystkie
zostały potwierdzone na I²C. Nie wysyłano pozycji 0°, 90° ani 180°.
Samo ACK nie mierzy prądu, momentu ani rzeczywistej pozycji serwa. Później operator
potwierdził odpięcie mechanizmu kanału 0 i odłączenie pozostałych pięciu serw.
Przeprowadzono pojedynczy test zadania 90° przez 0,25 s na CH0, po czym wyłączono
PWM. Fizyczny wynik testu i bezpieczne granice nie zostały jeszcze potwierdzone.

## Tryb zaawansowany w przeglądarce

1. Otwórz http://127.0.0.1:5000 (na Pi lub przez tunel SSH opisany w README) i wybierz **Tryb zaawansowany**.
2. Wybierz kanał oraz wpisz min/max odpowiednie dla mechanizmu. Zakres suwaka
   zmienia się natychmiast. Sama zmiana zakresu zatrzymuje ruch, nie porusza serwem.
3. Przesuń suwak — polecenie jest wysyłane od razu. Nie ma przycisku uzbrajania,
   obowiązkowego centrowania ani blokady „serwo nieskalibrowane”. Możesz też
   wpisać pozycję liczbową i zatwierdzić ją Enterem lub opuszczeniem pola.
4. **Prędkość ruchu** ustawia tempo 5–360°/s osobno dla wybranego serwa,
   również podczas testu. Np. 120°/s zadaje zmianę 90° w 0,75 s; faktyczny
   ruch zależy od możliwości serwa i obciążenia. Sama zmiana prędkości przy
   zatrzymanym serwie go nie uruchamia. **Jedź do min/max** stopniowo prowadzi
   do wybranego krańca z wybraną prędkością, a po osiągnięciu celu PWM jest zwalniane
   po 1 s. Pierwsze zadanie może oznaczać większy ruch: serwo nie raportuje
   położenia, a wskazane kąty są poleceniami, nie pomiarami.
5. **Test min ↔ max** porusza serwem ciągle między wpisanymi granicami.
   **Stop — wyłącz serwa** kończy ruch i wyłącza PWM wszystkich kanałów.
   Zmiana zakresu/kanału oraz zapis również zatrzymują test.
6. **Bieżąca → minimum/maksimum** kopiuje ostatnią wysłaną pozycję do limitu.
   W zwijanych ustawieniach znajdują się zero, pozycje powiek i kierunek suwaka.
   Po zwężeniu zakresu zero/open/closed są dopasowywane do nowych granic.
7. W zwijanej sekcji przypisań wybierz kanał dla każdej osi i powieki. Kanałów
   nie wolno powtarzać; dwa kanały można zamienić w jednej operacji zapisu.
8. **Zapisz do robota** kończy ruch i utrwala ustawienia, w tym prędkość,
   na Raspberry Pi.
   Do tej chwili wpisane limity działają w bieżącej karcie, lecz nie są zapisane
   na następne uruchomienie.

Dopuszczalny zakres protokołu wynosi 0–180°; nie oznacza to, że mechanizm może
przejść cały ten zakres. Wybieraj granice na podstawie rzeczywistego ruchu.
Pole `verified` starych profili nie ogranicza nowego sterowania suwakiem.

Punkt zerowy osi oczu to absolutny kąt, przy którym oczy patrzą na wprost.
Używa go główny przycisk **Na wprost**. Dla osi panel pokazuje zero i kierunek,
a dla powiek otwarcie i zamknięcie. Opcja kierunku odwraca suwak; dla osi
odwraca też korektę śledzenia twarzy. Nie zamienia punktów powiek.
**Mrugnij** prowadzi powieki do `closed`, a następnie do `open`, z zapisanymi
prędkościami. Takie same `open` i `closed` oznaczają brak ruchu tej powieki.
Po wybraniu kanału powieki sekcja tych punktów jest rozwinięta. Ustaw otwartą
powiekę suwakiem, kliknij **To jest otwarcie**, następnie ustaw zamkniętą i kliknij
**To jest zamknięcie**. Użyj **Zapisz do robota**. Min/max nie określają
automatycznie, który koniec zakresu jest otwarciem.
Panel główny pokazuje informację o takich kanałach, bez zgadywania ich punktów.
Przypisania zmieniają się bez ruchu sprzętu, a dane kalibracji pozostają przy
fizycznym kanale. Profil: `/home/oculix/oculix-robot/data/servo_profile.json`.

Zmiana karty/opuszczenie strony wysyła zatrzymanie; jeśli sieć zniknie,
sesja wygasa po 3 sekundach bez podtrzymania. Osobny watchdog sprawdza też,
czy pętla ruchu działa. Zapis i start usługi nie uruchamiają ruchu ani testu.
Nie zastępuje to fizycznego odłączenia zasilania przy awarii sterownika.

## Sterowanie główne

Po zapisaniu profilu wróć do głównego panelu. **Ręczne** i jego suwaki sterują
osiami oczu, **Na wprost** korzysta z ich zera, **Mrugnij** z punktów powiek,
a **Śledzenie** kieruje oczy na największą wykrytą twarz i automatycznie mruga.
Główne sterowanie korzysta z zapisanych min/max i prędkości każdego kanału.
Suwaki **Prędkość oczu** i **Prędkość powiek / mrugania** ustawiają odpowiednio
obie osie albo cztery powieki. Działają w trakcie ruchu i zapisują się automatycznie;
zmiana przy postoju nie włącza serw. Np. przejście 90° przy 30°/s trwa 3 s,
a przy 180°/s — 0,5 s (czas zadawany przez program). Prędkość nie zastępuje
punktów otwarcia i zamknięcia: identyczne punkty nadal oznaczają brak mrugnięcia.
Nie zmienia też fizycznych parametrów silnika. Po wysłaniu końcowej pozycji
zamknięcia robot czeka domyślnie 0,40 s, aby wolniejsze serwo zdążyło dojechać.
Podczas jego aktywności serwa utrzymują pozycję; **Podgląd / Stop** wyłącza PWM.
Przejście do kalibracji również kończy główną sesję sprzętową.

## Przygotowanie pierwszego serwa

1. Wyłącz wyjście zasilacza serw. Raspberry Pi może pozostać włączone.
2. Odepnij cięgno lub orczyk jednego serwa, aby wałek obracał się swobodnie.
3. Na pierwszy test odłącz pozostałe pięć serw od płytki. Zapisz numery kanałów
   i orientację wtyczek przed odłączeniem.
4. Potwierdź kanał wybranego serwa, ustawienie 5 V i limit prądu zasilacza.
5. Dopiero z odpiętym mechanizmem wyślij pojedynczy test pozycji 90° i obserwuj
   serwo oraz prąd. W razie napierania, drgań lub nieoczekiwanego ruchu odłącz zasilanie.

Serwo nie raportuje swojej pozycji przez LU9685. Początkowej pozycji nie można
odczytać programowo. Ruch do pierwszych 90° może być duży, dlatego wymaga
odpięcia mechanizmu. Nie ustawiaj wszystkich sześciu serw na 90° jednocześnie.

## Narzędzie przez SSH

Narzędzie SSH jest alternatywą dla trybu zaawansowanego. Nie uruchamiaj obu
jednocześnie — używają wspólnej blokady sprzętu. Kalibracja nie importuje
starego `serwa.py`. Sterowanie główne używa tego samego sterownika i blokady.

Wyłączenie sygnałów na całej płytce:

```bash
cd /home/oculix/oculix-robot
.venv/bin/python -m oculix_robot.calibrate --off
```

Po wykonaniu przygotowania, dla przykładowego kanału 9 (zastąp faktycznym):

```bash
.venv/bin/python -m oculix_robot.calibrate --channel 9 --linkage-free
```

Start narzędzia wyłącza PWM i czeka; nie centruje samoczynnie. Flaga
`--linkage-free` oznacza potwierdzenie operatora, że wybrany wałek nie obciąża
mechanizmu. Komenda `center` włącza tylko ten kanał w pozycji 90° na 0,25 s,
po czym wyłącza jego PWM. Przed pierwszym ruchem ustawia częstotliwość 50 Hz
przy wyłączonych kanałach. `center` można wykonać tylko raz w danej sesji.

| Polecenie | Działanie |
| --- | --- |
| `center` | Pierwsza pozycja 90°, tylko przy odpiętym mechanizmie |
| `+` / `-` | Zmiana ostatniej zadanej pozycji wybranego serwa o 1° |
| `off` | Wyślij wyłączenie PWM wszystkich kanałów |
| `show` | Ostatnia zadana pozycja i zapisane punkty |
| `mark min` / `mark max` | Oznacz bezpieczną granicę potwierdzoną obserwacją |
| `mark neutral` | Oznacz pozycję spoczynkową |
| `mark open` / `mark closed` | Oznacz otwarcie/zamknięcie powieki bez dociskania |
| `save` | Zapisz szkic punktów do `calibration_draft.json` |
| `quit` | Wyłącz PWM i zakończ |

Po pierwszym centrowaniu należy dopasować montaż orczyka/cięgna do pozycji
mechanizmu. Rób to z wyłączonym zasilaniem serw; nie obracaj na siłę wałka.
Ponowne podłączenie mechanizmu i testy krokami 1° wymagają bezpośredniej obserwacji.
Program pamięta pozycję zadaną, nie mierzy położenia po wyłączeniu PWM.
Po zmianie montażu sprawdź, czy ta pozycja odniesienia nadal odpowiada położeniu
wałka. Punkty graniczne zapisuj przed miejscem kontaktu lub wzrostu oporu.

Początkowa blokada programowa wynosi 45–135°. **Nie oznacza to bezpiecznego
zakresu złożonego mechanizmu** — jego ogranicznik może być znacznie bliżej.
Nie ma automatycznego przemiatania, wyszukiwania ograniczników ani ruchu do 0°/180°.
Punkty zapisują się jako szkic, bez automatycznego włączania sterownika w aplikacji.

## Ograniczenia i zasilanie

Po każdym teście program próbuje wyłączyć sygnał. Zwykłe zakończenie, Ctrl+C
i SIGTERM również uruchamiają wyłączenie wszystkich kanałów. To zabezpieczenie
programowe: utrata I²C, awaria procesu, SIGKILL lub zawieszenie systemu mogą
pozostawić PWM aktywne. Odłączenie zasilania serw jest fizycznym sposobem zatrzymania.
Restart lub wyłączenie zasilania samego sterownika może skasować stan wyłączenia
PWM; nie zakładaj, że zachowa on bezpieczne ustawienia po ponownym włączeniu.

Używany w tej instalacji adres I²C `0x00` został sprawdzony zapytaniem `FF FF`.
Nie podłączaj dodatkowych urządzeń do tej magistrali do czasu ustalenia adresowania
LU9685: `0x00` jest zarezerwowany dla general call. Program kalibracyjny używa
blokady pliku, by zapobiec uruchomieniu dwóch jego kopii równocześnie.

Źródła protokołu: [biblioteka LU9685](https://github.com/eleboys/LU9685),
[sterownik ESPEasy](https://espeasy.readthedocs.io/en/latest/Plugin/P178.html).
Pozycja ponad 200 wyłącza PWM; narzędzie używa `0xFF`.
Parametry serwa należy odnosić do konkretnej wersji MG90S:
[Tower Pro MG90S](https://towerpro.com.tw/product/mg90s-3/).
