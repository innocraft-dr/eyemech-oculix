# EyeMech ε3.2 na Raspberry Pi 4B — przegląd i pierwsze uruchomienie

Stan przeglądu: 18.09.2026. Przejrzano wszystkie osiem otrzymanych plików.
Dodano `diagnostyka.py`; oryginalne programy pozostały bez zmian.
Aktualizacja: połączono się z Raspberry Pi przez SSH i wdrożono osobną aplikację
`oculix_robot`: kamerę USB, detekcję twarzy i panel z symulacją serw. Instrukcja
bieżącego wdrożenia jest w [README.md](README.md). Poniżej pozostaje przegląd
oryginalnych programów. Sterownik I²C czeka na fizyczne podłączenie.

## Wniosek

Kod zawiera podstawę robota ze śledzeniem twarzy, mruganiem, oświetleniem i rozmową.
Do pierwszego uruchomienia należy wydzielić kamerę i sterowanie oczami, a mowę,
LED oraz gesty dołączać osobno. Obecny `main.py` wymaga wszystkich tych funkcji
i od razu wysyła pozycje do sześciu serw.

Nie uruchamiaj jeszcze `main.py` na złożonym mechanizmie: funkcja `calibration()`
wysyła do powiek skrajne wartości 0°/180°. To gotowe pozycje autora, a nie procedura
wykrywania bezpiecznego zakresu Twojego egzemplarza.

## Co robią otrzymane pliki

| Plik | Zadanie | Zależności / uwagi |
| --- | --- | --- |
| `main.py` | Uruchamia i nadzoruje osiem wątków | Importy od razu inicjują sprzęt; nie ma trybu „tylko oczy” |
| `kamera.py` | Odczyt kamery USB i podgląd przez Flask na porcie 5000 | OpenCV, Flask; domyślnie kamera nr 0; otwierana przy imporcie |
| `analiza.py` | Wykrywa największą twarz klasyfikatorem Haar i steruje dwiema osiami | Przetwarzanie 320×240; wygładzanie i martwa strefa; działa poza stanem IDLE |
| `serwa.py` | Wysyła komendy I²C, ustawia oczy i mruga | `smbus2`, magistrala 1, wpisany adres `0x80` |
| `stan.py` | Przechowuje stan IDLE / LISTENING / THINKING / SPEAKING | Początkowo IDLE; brak niezależnego stanu TRACKING |
| `led.py` | Animuje 12 diod NeoPixel | `board`, `neopixel`, pin MOSI; wymaga sprawdzenia zgodności biblioteki i podłączenia |
| `gesty.py` | Wykrywa szybkie poziome przesunięcia obszaru ruchu i zmienia LED | OpenCV, NumPy; to detekcja zmian obrazu, a nie rozpoznawanie dłoni |
| `mowa.py` | Hasło „robot”, rozpoznawanie mowy, odpowiedź modelu i synteza głosu | Mikrofon, SpeechRecognition/PyAudio, Google, serwer LM Studio, ElevenLabs, mpg123 i głośnik |

W starszym module `mowa.py` adres serwera ustawia zmienna `LM_STUDIO_URL`, a klucz TTS zmienna `ELEVENLABS_API_KEY`. Nazwa modelu i urządzenie dźwiękowe `hw:1,0` są wpisane w kodzie.

## Najważniejsze problemy przed uruchomieniem

1. **Identyfikacja płytki i protokołu.** Podane oznaczenie `LV9685-200U` wymaga
   potwierdzenia. Znaleziono dokumentację sterownika **LU9685-20CU**, ale nie jest
   to dowód, że właśnie taki znajduje się w robocie. LU9685 i PCA9685 różnią się
   protokołem; biblioteka PCA9685 nie może być wybrana tylko na podstawie podobnego
   wyglądu płytki. Zobacz [dokumentację implementacji ESP Easy](https://espeasy.readthedocs.io/en/latest/Plugin/P178.html).
2. **Adres `0x80` w `serwa.py`.** W typowym 7-bitowym adresowaniu Linux wartość
   ta wykracza poza zakres. Jeżeli dokumentacja płytki podaje pełny bajt adresowy
   zapisu `0x80`, adres 7-bitowy wynosi `0x40`. To zależność warunkowa, a nie ustalony
   adres Twojej płytki. Dostępne przykłady LU9685 mają niespójne opisy adresowania.
   Najpierw trzeba potwierdzić konkretny sprzęt i wynik diagnostyki.
   [Interfejs I²C w Linux](https://www.kernel.org/doc/html/latest/i2c/dev-interface.html).
3. **Ramka I²C do sprawdzenia.** Kod wysyła `[kanał, kąt, 0x0D, 0x0A]`.
   [Implementacja biblioteki LU9685](https://github.com/eleboys/LU9685/blob/main/src/LU9685.cpp)
   zapisuje pojedynczą pozycję jako kanał i wartość, bez tych dwóch końcowych bajtów.
   Wariant płytki/firmware trzeba ustalić przed zmianą ramki.
4. **Śledzenie zależy od mowy.** Stan początkowy to IDLE. Detekcja, ruch oczu,
   mruganie i gesty są wtedy zatrzymane. Dopiero moduł mowy zmienia stan po haśle
   „robot”. Samo wyłączenie wątku mowy nie uruchomi śledzenia.
5. **Brak kalibracji dla sześciu serw.** Funkcje `calibration()` i `default()`
   używają gotowych liczb. Potrzebne są: rzeczywisty kanał, kierunek, pozycja
   neutralna oraz mechaniczne minimum i maksimum każdego serwa. Ograniczenie
   ogólne 0–180° nie chroni złożonego mechanizmu przed dojściem do oporu.
6. **Regulator nie uwzględnia właściwie ruchomej kamery.** W `analiza.py`
   wyrażenia `90 - error_x * Kp` i `90 - error_y * Kp` wyznaczają za każdym razem
   pozycję względem środka serwa. Jeżeli oko obróci się i twarz znajdzie się na
   środku obrazu, zadanie wraca do 90°, zamiast utrzymać nowy kierunek spojrzenia.
   Przy kamerze w oku potrzebna jest korekta bieżącego zadania na podstawie błędu,
   z uwzględnieniem czasu, limitów, kierunku osi i opóźnienia kamery. Obecny kod
   może pozostawiać błąd położenia albo powodować kołysanie.
7. **Start i zatrzymanie wymagają uporządkowania.** Otwarcie I²C, kamery i LED
   następuje przy importach, przed konfiguracją logowania. Wyjście ponownie
   ustawia skrajne pozycje powiek, nie zatrzymuje współpracujących wątków,
   nie zwalnia jawnie kamery/I²C i nie obsługuje SIGTERM. Na tym etapie nie należy
   dodawać automatycznego startu jako usługi.
8. **Ruch oka zakłóca gesty.** Kamera porusza się wraz z mechanizmem, więc ruch
   całego tła może zostać potraktowany jako machnięcie. Ten moduł warto włączać
   dopiero po uruchomieniu śledzenia i uwzględnieniu ruchu kamery.

## Mapa serw wynikająca z kodu

To odczyt komentarzy autora, **nie potwierdzenie Twojego okablowania**.
Nazwy „lewa/prawa” wymagają także ustalenia perspektywy.

| Kanał płytki | Funkcja według `serwa.py` | Pozycja `calibration()` | Pozycja `default()` |
| --- | --- | --- | --- |
| 15 | Oczy lewo/prawo | 90° | 90° |
| 12 | Oczy góra/dół | 90° | 90° |
| 9 | Górna prawa powieka | 0° | 40° |
| 6 | Dolna prawa powieka | 180° | 140° |
| 3 | Dolna lewa powieka | 0° | 40° |
| 0 | Górna lewa powieka | 180° | 140° |

Numery kanałów płytki nie są numerami GPIO Raspberry Pi.
W [instrukcji mechanizmu autora](https://github.com/will-cogley/EyeMech_Epsilon/blob/main/README.md)
kalibracja obejmuje ustawienie oczu na wprost, spotkanie powiek pośrodku i dopiero
wtedy zamocowanie orczyków. Sterowanie opisane dla Pico nie jest programem dla
Raspberry Pi 4B z Linuxem.

## Pierwszy krok na Raspberry Pi: system i kamera

Skopiuj `diagnostyka.py` na Raspberry Pi i uruchom w jego katalogu:

```bash
python3 diagnostyka.py
```

Skrypt wymaga wyłącznie biblioteki standardowej Pythona. Wypisze raport JSON
z systemem, modelem Pi, wersją Pythona, dostępnością modułów i urządzeń `/dev`.
Pole `python_bits` dotyczy procesu Pythona; `machine` opisuje architekturę
raportowaną przez system. Raport nie ustala adresu kontrolera I²C.

Na Raspberry Pi OS do testu kamery i diagnostyki interfejsów zainstaluj:

```bash
sudo apt update
sudo apt install python3-opencv v4l-utils i2c-tools
v4l2-ctl --list-devices
```

Wybierz urządzenie USB zdolne do przechwytywania obrazu; jedna kamera może tworzyć
więcej niż jeden `/dev/video*`. Wypisane urządzenia kodeków nie są kamerą.
Sprawdź wybrany węzeł, przykładowo:

```bash
v4l2-ctl --device=/dev/video0 --all
python3 diagnostyka.py --camera /dev/video0 --save-frame obraz_testowy.jpg
```

Skrypt próbuje odebrać 30 klatek, prosi kamerę o MJPEG 640×480 / 15 FPS i raportuje
rzeczywiście otrzymany rozmiar oraz tempo odczytu. Ustawienia zależą od możliwości
kamery. Zapisuje ostatnią klatkę lokalnie; wymaga nowej nazwy pliku.
Nie wymaga monitora, Flask, mikrofonu, LED ani bibliotek do serw.
Nie steruje serwami i nie udostępnia obrazu w sieci.
Wynik `camera_test.ok: true` oznacza powodzenie testu odczytu, nie śledzenia twarzy.

Jeżeli proces zatrzyma się na wywołaniu sterownika kamery, można ograniczyć czas
całego testu poleceniem `timeout 25s python3 diagnostyka.py --camera 0`.
Limit czasu wewnątrz pętli nie przerywa blokującego wywołania sterownika.

## Drugi krok: I²C i zasilanie

Najpierw potwierdź model płytki, model serw i sposób ich zasilania.
Serwa powinny otrzymywać zasilanie odpowiednie dla swojego modelu z toru
o wystarczającej wydajności prądowej. Zakres napięcia płytki nie jest automatycznie
zakresem napięcia serw. Nie zasilaj sześciu serw z pinu 3,3 V ani GPIO Raspberry Pi.

Sygnały po stronie Raspberry Pi 4B:

| Raspberry Pi — numer fizyczny pinu | Sygnał | Płytka sterownika |
| --- | --- | --- |
| 3 | GPIO2 / SDA1 | SDA |
| 5 | GPIO3 / SCL1 | SCL |
| 6 | GND | GND wspólne z masą zasilania serw |

Linie SDA/SCL muszą mieć poziomy zgodne z 3,3 V. Sposób podłączenia zasilania
logiki `VCC`/`DVCC` i zasilania serw `V+` zależy od potwierdzonej płytki; nie
zwieraj tych szyn na podstawie samego podobieństwa do PCA9685.
[Dokumentacja GPIO Raspberry Pi](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#gpio).

Włącz I²C poleceniem `sudo raspi-config`, następnie wybierz
`Interface Options` → `I2C` → włączenie interfejsu. W razie potrzeby uruchom Pi ponownie.
[Dokumentacja konfiguracji](https://www.raspberrypi.com/documentation/computers/configuration.html#enable-or-disable-i2c).

Po potwierdzeniu prawidłowego zasilania logiki, z odłączonym zasilaniem serw:

```bash
i2cdetect -l
ls -l /dev/i2c-1
sudo i2cdetect -y 1
```

Skan wysyła zapytania na magistralę. Wykonaj go dla magistrali z omawianym
sterownikiem, bez innych nierozpoznanych urządzeń. Wynik `40` oznacza odpowiedź
pod adresem 0x40, ale nie rozpoznaje modelu układu. Same kreski nie rozstrzygają,
czy winny jest adres, połączenie, zasilanie czy zgodność odpowiedzi na skan.
Nie zmieniaj adresu na podstawie przypuszczenia i nie wykonuj automatycznych
przemiatań serw od 0 do 180°.

## Docelowy pierwszy wariant programu

Przepływ danych:

```text
Kamera USB → najnowsza klatka → detekcja twarzy → błąd względem środka obrazu
                                             ↓
                               regulator + ograniczenie prędkości
                                             ↓
                          kalibracja osi i powiek → sterownik I²C
                                             ↓
                                2 serwa oczu + 4 serwa powiek
```

Kolejność dalszych prac:

1. Potwierdzić obraz z kamery i model/adres płytki.
2. Uruchomić ręczny test pojedynczego kanału oraz zapisać zakresy i pozycje
   neutralne. Pierwsze ustawienie serwa przy nieznanej pozycji może być skokowe;
   kalibrację mechaniczną wykonać z odłączonym cięgnem/orczykiem, gdy jest to potrzebne.
3. Wydzielić sterownik I²C z jawnym otwieraniem/zamykaniem, blokadą dostępu,
   walidacją kanałów i limitami dla każdego serwa. Dodać tryb symulacji.
4. Dodać niezależny tryb śledzenia bez mowy; skorygować regulator dla ruchomej
   kamery i potwierdzić znak ruchu każdej osi małymi ruchami.
5. Dodać skoordynowane powieki i mruganie w skalibrowanym zakresie. Ustalić
   pozycję po utracie twarzy i reakcję na utratę kamery/I²C.
6. Dodać podgląd i konfigurację. Sprawdzić obciążenie Pi i zmierzone FPS.
7. Dołączyć opcjonalnie mowę, LED i gesty. Dopiero po testach dodać usługę startową.

Konfiguracja powinna przechowywać model/protokół kontrolera, magistralę i adres
7-bitowy, mapę sześciu kanałów, limity i kierunki, pozycje powiek oraz ustawienia
kamery i regulatora. Adresy usług i dane dostępu do mowy również powinny być
konfigurowalne; klucze API poza kodem.

## Co jest potrzebne do następnego etapu

- Wynik `python3 diagnostyka.py` uruchomionego na Raspberry Pi.
- Dokładne oznaczenie lub link do zakupionego kontrolera.
- Model serw, napięcie i wydajność zasilacza oraz opis połączenia mas.
- Potwierdzenie kanałów serw względem tabeli powyżej.
- Wynik testu kamery; po sprawdzeniu okablowania również wynik skanu I²C.

Sprawdzono składnię wszystkich otrzymanych plików. Poprawna składnia nie
potwierdza instalacji bibliotek, zgodności sprzętu ani bezpieczeństwa zakresów ruchu.
