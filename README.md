# Oculix — EyeMech ε3.2 na Raspberry Pi 4B

Wersja 0.12.0: gest myślenia korzysta domyślnie z 65% całego zakresu każdej osi zapisanego w kalibracji zaawansowanej, a jego pionowe okno jest przesunięte ku górze. Kamera szacuje też uwagę rozmówcy na podstawie stabilnie widocznej twarzy na wprost, jej położenia i rozmiaru oraz wykrytych oczu. Robot zaprasza do rozmowy dopiero po około 3 s ciągłej uwagi, więc nie powinien zaczepiać zwykłego przechodnia. Panel pokazuje stan i czas uwagi. Wersja 0.11.0 dodała kontrolowany dostęp do bieżącej pogody z Open‑Meteo oraz do wyszukiwania informacji w polskiej Wikipedii. Pytanie o pogodę może wskazać miasto i dzień, np. „Jaka pogoda jutro w Krakowie?”, albo użyć lokalizacji zapisanej w panelu. Jawne polecenia „wyszukaj…”, „poszukaj informacji…” i „sprawdź w internecie…” pobierają krótki materiał z Wikipedii, który model streszcza zgodnie z zasadami rozmowy publicznej. Panel pokazuje źródła ostatniej odpowiedzi. Aplikacja łączy się wyłącznie ze stałymi adresami tych dwóch usług, ogranicza rozmiar odpowiedzi i traktuje pobrany tekst jako niezaufane dane, nie instrukcje. Nie jest potrzebny klucz API. Wcześniejsze funkcje obejmują poprawną odmianę wieków zapisanych cyframi rzymskimi, głosowe zatrzymywanie nasłuchu, rzadsze i różnorodne zachowanie podczas myślenia, szybkie lokalne odpowiedzi, łączenie fragmentów wypowiedzi, naturalniejszy styl rozmowy, ciągły nasłuch, wskaźnik mikrofonu, regulację głośności, pamięć rozmowy, wybór modelu lokalnego lub internetowego, bezpieczny tryb publiczny, śledzenie twarzy i sterowanie oczami oraz powiekami przez I²C. **Sterowanie główne używa zapisanego profilu z trybu
zaawansowanego. Podgląd / Stop wyłącza PWM; Ręczne, Śledzenie, Na wprost i Mrugnij
sterują sprzętem. Otwarcie strony i start usługi nie wywołują ruchu.**

## Uruchomienie na robocie

W konfiguracji przykładowej otwórz **http://127.0.0.1:5000/** na Raspberry Pi. Z własnego komputera uruchom tunel SSH poleceniem `ssh -L 5000:127.0.0.1:5000 użytkownik@adres-robota`, podstawiając swoje konto i adres Pi. Następnie otwórz ten sam adres w przeglądarce na komputerze.
Usługa `oculix.service` uruchamia aplikację po starcie Raspberry Pi.
Aktualny kod znajduje się w `/home/oculix/oculix-robot/oculix_robot`.

```bash
sudo systemctl status oculix --no-pager
journalctl -u oculix -n 60 --no-pager
sudo systemctl restart oculix
sudo systemctl stop oculix
```

Panel daje dostęp do kamery i sterowania sprzętem. W konfiguracji przykładowej nasłuchuje na interfejsie lokalnym. Przy dostępie zdalnym operatora uwierzytelnia SSH. Każdy, kto ma bezpośredni dostęp do panelu, może wydać polecenia. Pogoda i wyszukiwanie korzystają z wychodzących połączeń z Open-Meteo i Wikipedią.

## Funkcje panelu

Główny panel ma suwaki **Prędkość oczu** (obie osie) i **Prędkość powiek / mrugania**
(wszystkie cztery powieki), w zakresie 5–360°/s. Zmiana działa podczas ruchu,
bez resetowania celu lub mrugnięcia, i zapisuje się automatycznie w profilu.
Sama zmiana prędkości przy postoju nie uruchamia serw. Gdy kanały mają różne
prędkości, panel pokazuje przedział; przesunięcie suwaka ustawia jedną wartość
dla całej wybranej grupy. Indywidualne prędkości nadal można zapisać w kalibracji.

Przycisk **Tryb zaawansowany** otwiera wybór kanału 0–15 i suwak sterowania na
żywo. Min/max zmieniają zakres natychmiast, bez zapisu. Przyciski dojazdu do
min/max oraz ciągły test wahadłowy używają aktualnie wpisanych limitów.
Suwak **Prędkość ruchu** ustawia 5–360°/s osobno dla każdego kanału,
także podczas trwającego ruchu lub testu. Zmiana prędkości przy postoju
nie uruchamia serwa. **Zapisz do robota** utrwala również prędkość.
**Zapisz do robota** utrwala zakresy, punkty i przypisania. Zero, powieki,
odwracanie kierunku i mapa kanałów są w zwijanych ustawieniach. Dla powiek
sekcja punktów otwiera się od razu: **To jest otwarcie** i **To jest zamknięcie**
zapamiętują ostatnią wysłaną pozycję; następnie użyj **Zapisz do robota**.
Instrukcja: [KALIBRACJA.md](KALIBRACJA.md).

Wartość prędkości określa tempo zmian pozycji wysyłanych przez program; nie
zmienia fizycznych parametrów silnika serwa. Podczas mrugnięcia końcowa pozycja
zamknięcia jest utrzymywana przez `tracking.blink_hold_seconds` (domyślnie
0,40 s), aby wolniejsze lub obciążone serwo zdążyło domknąć powiekę.

- Obraz MJPEG z kamery USB; największa wykryta twarz zaznaczona jako cel.
- Obrót obrazu o 90° i odbicie lustrzane. Zmiana orientacji zatrzymuje śledzenie.
- Podgląd / Stop: analiza obrazu przy wyłączonym PWM serw.
- Śledzenie: szybka korekta spojrzenia, odrzucanie krótkich zakłóceń i przewidywanie kierunku ruchu twarzy.
  Po wyjściu twarzy z kadru oczy przez krótki czas podążają w ostatnim kierunku,
  w granicach zapisanej kalibracji, a następnie łagodnie wracają na wprost.
- Ręczne: suwaki dwóch osi działające na żywo. Na wprost używa zapisanego zera
  każdej osi. Mrugnij używa otwarcia/zamknięcia czterech powiek i czeka, aż
  osiągną cel przy zapisanych prędkościach. Samo Mrugnij nie przestawia osi oczu.
- Przypisania, min/max, prędkości i kierunki w głównym sterowaniu pochodzą
  z `data/servo_profile.json`. Zapis w kalibracji odświeża je od razu.
- Główne sterowanie i kalibracja mają wspólną wyłączną sesję sprzętową.
  Wejście do kalibracji, ukrycie karty i brak podtrzymania przez 3 s kończą
  sterowanie główne. Podczas aktywnej sesji głównej serwa utrzymują pozycję.
- Wskazania sześciu kanałów serw i faktycznie zmierzonych FPS.
- Automatyczne ponawianie odczytu po utracie kamery. Brak kamery nie zamyka panelu.
- Podgląd dla maksymalnie trzech równoczesnych klientów, żeby transmisje nie
  zajęły wszystkich wątków serwera.

Na starcie tryb `preview`, bez automatycznego uruchamiania serw. Odczyt kamery i detekcja
działają w osobnych wątkach; analizowana jest najnowsza klatka. JPEG jest kodowany
raz na klatkę, wspólnie dla odbiorców. Domyślnie kamera pracuje w 640×480 MJPEG,
a detekcja na pomniejszonym obrazie o szerokości 320 px, do 20 razy na sekundę.

Ustawienia trybu, spojrzenia i orientacji zmieniane w panelu obowiązują do
restartu usługi. Trwałe ustawienia kamery/analizy są w `config.json`; ustawienia
serw zapisuje przycisk „Zapisz do robota” w trybie zaawansowanym. Grupowe suwaki
prędkości z panelu głównego zapisują zmiany automatycznie.

### Szybsze śledzenie i chwilowa utrata twarzy

Regulator wylicza kierunek i prędkość twarzy, uwzględniając zadane położenie
kamery w chwili pobrania klatki. Dzięki temu sam ruch oka z kamerą nie jest
traktowany jako ruch człowieka. Używa krótszego wygładzania, kompensuje wiek
klatki i wyprzedza ruch o 0,12 s. Nie rozpoznaje tożsamości osoby: nadal wybiera
największą wykrytą twarz.

Po co najmniej dwóch wykryciach może kontynuować ruch przez maksymalnie 0,9 s
od ostatniego wykrycia i do 20° od pozycji przy utracie twarzy, osobno na każdej
osi. Prędkość stopniowo maleje; panel pokazuje „Podążam za ostatnim ruchem”.
Po potwierdzeniu ponownego wykrycia robot koryguje cel. Stop, zmiana trybu/orientacji i błąd kamery
kasują przewidywanie. Brak nowych przetworzonych klatek przez 0,6 s zatrzymuje
śledzenie także wtedy, gdy termin przewidywania jeszcze nie minął.

Detekcja musi być spójna przez trzy kolejne klatki, zanim zacznie sterować oczami.
Prędkość twarzy jest wyliczana z okna kilku pomiarów; drobne skoki prostokąta
detektora wewnątrz martwej strefy nie tworzą już sztucznego ruchu góra–dół.
Po 2 s bez potwierdzonej twarzy oczy wracają do zapisanych punktów zerowych
z prędkością najwyżej 35°/s. Pojedyncze fałszywe wykrycie nie przerywa powrotu.

Ustawienia w `config.json`, sekcja `tracking`:

| Parametr | Domyślnie | Znaczenie |
| --- | ---: | --- |
| `gain` | 75 | Siła korekty położenia; wcześniej 25 |
| `max_speed` | 90 | Limit prędkości śledzenia w °/s; obowiązuje też limit zapisany dla serwa |
| `deadzone` | 0.05 | Martwa strefa względem połowy szerokości/wysokości obrazu |
| `prediction_seconds` | 0.9 | Czas od ostatniej twarzy; 0 wyłącza podążanie bez detekcji |
| `prediction_degrees` | 20 | Maksymalny dodatkowy ruch każdej osi po utracie twarzy |
| `lookahead` | 0.12 | Wyprzedzenie ruchu przy widocznej twarzy, w sekundach |
| `horizontal_fov`, `vertical_fov` | 60, 45 | Przybliżone kąty widzenia kamery w stopniach |
| `acquire_frames` | 3 | Liczba kolejnych zgodnych wykryć potrzebnych do rozpoczęcia śledzenia |
| `velocity_window` | 0.3 | Okno estymacji prędkości, które tłumi drgania detektora |
| `return_seconds` | 2.0 | Czas bez potwierdzonej twarzy przed powrotem na wprost |
| `return_speed` | 35 | Maksymalna prędkość powrotu na wprost w °/s |

Pozycja kamery jest szacowana z poleceń serw, bez enkoderów. Kąty widzenia są
przybliżone; rzeczywistą skuteczność należy sprawdzić ruchem twarzy przed robotem.
Zapisane przypisania kanałów, kierunki i mechaniczne limity nadal obowiązują.
`camera.fixed_fps=true` wyłącza `exposure_dynamic_framerate`, jeśli kamera
obsługuje ten parametr. Podczas pomiaru 16.10.2026 zwiększyło to odczyt
z około 7 do 15 FPS. W słabym świetle obraz może być ciemniejszy.

Wdrożenie paczki `oculix-tracking.tar.gz`: `bash deploy/install_tracking.sh`.
Skrypt testuje paczkę, zapisuje kopię `backups/before-tracking-*.tar.gz`,
wyłącza PWM, aktualizuje parametry śledzenia i restartuje usługę.
Zachowuje profil serw oraz ustawienia rozmowy. Po wdrożeniu odśwież panel
i włącz „Śledzenie”; usługa startuje w podglądzie.

Weryfikacja 16.10.2026: 127 testów Python na Pi i cztery zestawy testów
interfejsu przeszły. Po restarcie kamera i detekcja osiągały około 15 FPS.
Kamera wymaga ustawienia stałego FPS po odczycie pierwszej klatki; kod robi to
przy każdym otwarciu urządzenia. W symulacji ruchu 18°/s przy 7 FPS, opóźnieniu
100 ms i zaniku detekcji na 400 ms średni błąd zmalał z 21,1° do 2,4°.
To wynik modelu symulacyjnego, nie pomiar rzeczywistego mechanizmu. Próba
śledzenia z użytkownikiem pozostaje do wykonania. Profil serw (rewizja 28)
oraz konfiguracja głosu zostały zachowane.

## Konfiguracja i biblioteki

Początkowa konfiguracja: `config.example.json`; rzeczywista: `config.json`
w katalogu instalacji. Domyślna mapa i zakresy pochodzą z otrzymanego `serwa.py`.
**Nie są wynikiem kalibracji tego egzemplarza.** Sprzętowe sterowanie główne
wymaga zapisanego profilu `data/servo_profile.json`, który zastępuje te zakresy
i kanały. Pole `servos.backend=simulation` pozostaje dla zgodności starszych
plików konfiguracyjnych; aktualne API zgłasza `backend=lu9685`.

Pakiety systemowe:

```bash
sudo apt install python3-venv python3-opencv opencv-data python3-flask python3-waitress python3-smbus2 v4l-utils i2c-tools
python3 -m venv --system-site-packages .venv
cp config.example.json config.json
.venv/bin/python -m oculix_robot --config config.json
```

Do uruchomienia ręcznego najpierw zatrzymaj usługę — jedna aplikacja powinna
mieć dostęp do kamery. OpenCV i pozostałe biblioteki pochodzą z repozytoriów
systemu; środowisko wirtualne korzysta z nich przez `--system-site-packages`.
Wywołanie `cp` w przykładzie dotyczy nowej instalacji, bez istniejącego config.json.

## Sprawdzenie

```bash
.venv/bin/python -m unittest discover -s tests -v
# Testy zdarzeń interfejsu na komputerze z Node.js (bez ruchu sprzętu):
node tests/test_servo_ui.js
node tests/test_robot_ui.js
node tests/test_speed_ui.js
curl -f http://127.0.0.1:5000/healthz
curl -f http://127.0.0.1:5000/api/status
```

`/healthz` zwraca HTTP 200 przy świeżym przetworzonym obrazie, 503 przy jego braku.
`hardware_active` oznacza aktywny sygnał PWM z jednego z paneli; nie jest
pomiarem ruchu. `hardware_uncertain` sygnalizuje niepotwierdzone wyłączenie.
Testy jednostkowe używają atrap sterownika, bez komend do rzeczywistych serw.

Sprawdzenie działającej usługi bez poruszania prawdziwymi serwami:

```bash
.venv/bin/python -m deploy.verify_robot
# Osobny test klasyfikatora na przykładowym zdjęciu z repozytorium OpenCV:
.venv/bin/python -m deploy.verify_detector
```

Drugi test pobiera obraz testowy przez internet i nie dotyka kamery ani I²C.
Nie podmienia obrazu pokazywanego w panelu.

Podczas wdrożenia 18.09.2026 kamera USB działała w 640×480, około 7 FPS.
Powiekę pozostawiono zamkniętą z powodu braku zasilania serw — obraz przedstawia
jej wnętrze. Śledzenie twarzy na żywo wymaga odsłonięcia obiektywu.

## Zapisany profil i prawdziwe serwa

Kalibracja pojedynczych serw jest dostępna w panelu, w trybie zaawansowanym,
oraz przez osobne narzędzie SSH opisane w [KALIBRACJA.md](KALIBRACJA.md).
Przeprowadzono krótki test zadania 90° kanałowi 0 po potwierdzeniu mechanicznego
odpięcia tego serwa przez operatora. Nie stanowi to kalibracji całego mechanizmu.

Profil jest zapisywany atomowo w `data/servo_profile.json` i wczytywany po
restarcie. Zawiera mapę elementów i parametry każdego fizycznego kanału:
`min`, `max`, `zero`, `open`, `closed`, `inverted`, `verified`, `speed` (°/s).
Starsze profile bez `speed` otrzymują dotychczasowe 30°/s w pamięci aplikacji;
plik zmienia się dopiero po zapisie. Ich zakresy i przypisania są zachowane.
Zapis wyłącza sesję sprzętową i odświeża mapę oraz punkty sterowania głównego.
Nie włącza automatycznie sprzętowego śledzenia ani mrugania.

Sesja sterowania należy do jednej karty przeglądarki. Zatrzymanie sesji,
przełączenie/opuszczenie karty, restart aplikacji lub brak podtrzymania sesji
przez 3 sekundy powodują próbę wyłączenia PWM. Osobny watchdog wykrywa także
zatrzymanie pętli ruchu. Kolejne zadania osiągane są stopniowo z wybraną
prędkością 5–360°/s (domyślnie 30°/s). Jest to tempo zadawania pozycji;
rzeczywista prędkość wałka zależy także od serwa i obciążenia.
Pierwsze zadanie ustawia kąt bez znajomości faktycznego położenia wałka.
W kalibracji po dojściu do pozycji PWM jest zwalniane po 1 s. Test wahadłowy utrzymuje PWM
i powtarza przejścia min–max do Stop, zmiany zakresu/kanału lub utraty sesji.
Pole `verified` zachowano dla zgodności profilu; nie blokuje sterowania na żywo.
Awaria I²C lub procesu może uniemożliwić wyłączenie — to nie jest sprzętowy
wyłącznik zasilania. Blokada `data/hardware.lock` zapobiega jednoczesnemu użyciu
narzędzia SSH i panelu. Błąd odczytu profilu blokuje start zamiast uruchamiać
niezweryfikowane zakresy.

Test po podłączeniu płytki (18.09.2026): magistrala `/dev/i2c-1`, odpowiedź ACK
pod adresem `0x00`. Zwykły `i2cdetect -y 1` nie pokazywał urządzenia, ponieważ
pomija ten adres. Ukierunkowany test `i2cdetect -a -y -q 1 0x00 0x02` wykazał `00`.
Następnie wysłano wyłącznie zapytanie diagnostyczne `FF FF` i odczytano dwa bajty
`FF FF`, zgodnie z [testem ping biblioteki LU9685](https://github.com/eleboys/LU9685).
Nie wysyłano resetu, ustawień PWM ani pozycji serw. Potwierdza to komunikację,
nie sprawność zasilania serw ani poprawność ich ruchu. `0x00` jest adresem
zarezerwowanym (general call); nie należy dokładać innych urządzeń przed
ustaleniem docelowego adresowania sterownika. Nie kopiować bez weryfikacji
wartości `0x80` z oryginalnego programu jako standardowego adresu 7-bitowego.

Do rozpoczęcia ruchu potrzebne są: potwierdzony model płytki, parametry zasilania
serw i rzeczywista mapa kanałów. LU9685 oraz PCA9685 mają różne protokoły.
Należy sprawdzić adres 7-bitowy i ramkę komunikacji, następnie skalibrować
mechanicznie każdą oś/powiekę przed dodaniem sterownika sprzętowego do aplikacji.
Nie wolno po prostu uruchomić starego `serwa.calibration()` na złożonym robocie:
wysyła ono skrajne pozycje 0°/180°.

LED i gesty pozostają w oryginalnych programach jako materiał do kolejnych etapów.
Nowa obsługa mowy jest w `oculix_robot/voice.py` i `voice_io.py`; nie uruchamia
starego `mowa.py`. Na Raspberry Pi oryginały są w katalogu `legacy/`.

## Rozmowa, mikrofon i głos

Panel **Porozmawiaj z Oculix** pozwala wpisać pytanie albo nagrać je mikrofonem
podłączonym do Raspberry Pi. Model **Gemma 2 9B** działa w LM Studio na PC
przez tunel SSH z portu `127.0.0.1:12345` robota do `127.0.0.1:1234` PC.
Polski Vosk rozpoznaje mowę na robocie, a Piper z głosem
Gosia tworzy odpowiedź dźwiękową. Nagrania nie są wysyłane do Google ani ElevenLabs.
Przy modelu lokalnym do PC trafiają tekst pytania i krótka historia rozmowy; po wybraniu
API te dane trafiają do skonfigurowanego dostawcy internetowego. Historia robota jest
przechowywana w RAM (6 ostatnich par), kasowana przez „Nowa rozmowa” i restart.
LM Studio może mieć własne logowanie żądań, zgodnie z ustawieniami tej aplikacji.

1. Na PC uruchom z katalogu projektu `powershell -ExecutionPolicy Bypass -File
   deploy/start_voice_pc.ps1`. Skrypt uruchamia LM Studio i tunel SSH, korzystając
   z klucza w Pageant. PC i LM Studio muszą pozostać włączone. Po restarcie PC,
   robota lub zerwaniu sieci uruchom skrypt ponownie. Przy zmianie IP robota podaj
   `-RobotHost`. Skrypt działa na żądanie, nie instaluje zadania autostartu.
2. Podłącz mikrofon USB do Raspberry Pi; `input_device=auto` wybierze pierwsze
   wykryte wejście ALSA. Głośnik aktywny lub wzmacniacz podłącz do jacka 3,5 mm.
   Ustawione wyjście to `plughw:CARD=Headphones,DEV=0`.
3. Otwórz panel, rozwiń „Dźwięk i połączenie”, użyj „Sprawdź połączenie” i „Test
   głośnika”. Brak mikrofonu nie blokuje pytań wpisywanych w formularzu.
   Suwak „Głośność robota” reguluje odpowiedzi, powitania i test głośnika w zakresie
   0–100%; poziom jest zapisywany automatycznie i pozostaje po restarcie. To poziom
   syntezy Piper. Niezależny poziom systemowego wyjścia jack jest ustawiany na 100%
   (`+4,00 dB`) przy każdym uruchomieniu Oculixa.
   W polu „Lokalizacja robota” wpisz nazwę miejsca, np. `Opole, Polska`, i zapisz.
   Wartość pozostaje na robocie po restarcie i jest używana w odpowiedziach.
4. Nasłuch uruchamia się automatycznie razem z usługą. Podejdź i zadaj pytanie
   zwykłym zdaniem, bez hasła „robot” i bez klikania. Vosk sam wykrywa ciszę po
   wypowiedzi; robot odpowiada i wraca do nasłuchu. „Wznów nasłuch” służy tylko
   do ponownego uruchomienia rozmowy po ręcznym zatrzymaniu lub błędzie. Pasek
   **Sygnał mikrofonu** zmienia się na żywo: sam ruch paska potwierdza, że wejście
   audio działa, a „Rozpoznaję mowę” oznacza, że Vosk zaczął składać słowa.
5. Przycisk „Stop głosu” przerywa nagrywanie, zapytanie do modelu, syntezę lub odtwarzanie.
   Podczas nasłuchu można też powiedzieć „stop głosu”, „wyłącz nasłuch”, „przestań
   słuchać” albo „koniec rozmowy”. Opadający dwuton potwierdza wykonanie polecenia.
   Mikrofon nie nagrywa podczas odpowiedzi. Zamknięcie strony nie kończy
   włączonego nasłuchu; zatrzymaj go przyciskiem. Po restarcie nasłuch włącza się ponownie.

Dwa rosnące tony oznaczają rozpoczęcie nasłuchu. Krótszy sygnał po wypowiedzi
potwierdza zapisanie pytania. Jeśli odpowiedź nie jest gotowa po 1,1 s, Oculix
losuje sposób oczekiwania, ale dopiero po ustaleniu, że pytanie wymaga modelu.
Domyślnie w 30% przypadków wypowiada jedną z siedmiu krótkich fraz, a w pozostałych
odtwarza dyskretny sygnał. Po frazie głosowej następne oczekiwanie zawsze jest
dźwiękowe. Gotowe odpowiedzi robota, takie jak jego imię, są podawane od razu.
Nie powtarza tej samej frazy ani
gestu dwa razy z rzędu. Gotowa odpowiedź czeka na naturalne zakończenie rozpoczętej
frazy, dzięki czemu wypowiedzi nie nachodzą na siebie. „Stop głosu” przerywa ją
od razu. Sygnały gotowości i końca nagrania można wyłączyć przez
`voice.status_sounds=false`; ich głośność ustawia `voice.status_volume` w zakresie
0–100, domyślnie 18. Frazy oczekiwania używają zwykłej głośności robota.

Podczas dłuższego oczekiwania robot wybiera jeden z czterech ruchów: kieruje wzrok
wyraźnie ku górze i zmienia stronę w różnej kolejności. Gest korzysta z bieżącej
pozycji, zapisanych limitów i prędkości osi. Nie włącza sam PWM ani śledzenia;
działa tylko podczas aktywnej sesji trybu **Śledzenie**. Po zakończeniu natychmiast
wraca do śledzenia widocznej twarzy. Stop, tryb podglądu i utrata sesji sprzętowej
kończą gest. Ustawienia w sekcji `voice` pliku `config.json`:

| Parametr | Domyślnie | Znaczenie |
| --- | ---: | --- |
| `thinking_voice` | `true` | Włącza losowane frazy podczas dłuższego oczekiwania |
| `thinking_voice_chance` | `30` | Procentowa szansa frazy głosowej; pozostałe oczekiwania używają sygnału, zakres 0–100 |
| `thinking_motion` | `true` | Włącza różnorodne gesty wzroku w trybie śledzenia |
| `thinking_delay_ms` | `1100` | Zwłoka przed frazą i gestem; zakres 300–5000 ms |
| `thinking_motion_percent` | `65` | Część pełnego zakresu każdej osi używana przez gest; zakres 20–80%. Okno pionowe jest przesunięte ku górze |
| `utterance_merge_ms` | `700` | Czas na połączenie dalszego fragmentu wypowiedzi po krótkiej pauzie; zakres 200–1500 ms |

Po wyłączeniu `thinking_voice` pozostaje wcześniejszy dyskretny sygnał oczekiwania.

### Model lokalny lub internetowy

Lista **Model odpowiedzi** pozwala wybrać lokalną Gemmę 2 9B albo model przez API.
Domyślnie używana jest Gemma na PC. Opcja internetowa jest nieaktywna, dopóki
na robocie nie ma klucza. Klucz wpisuje się w ukrytym polu przez SSH; nie trafia
do panelu, `config.json`, archiwum wdrożeniowego ani historii poleceń:

```bash
cd /home/oculix/oculix-robot
bash deploy/configure_online_api.sh
```

Po zapisaniu klucza odśwież panel i wybierz **OpenAI API — GPT-6 Luna**. Zmiana
modelu kasuje krótką historię rozmowy. Jeśli API nie odpowie, robot automatycznie
spróbuje modelu lokalnego i pokaże ten fakt w panelu. Przycisk **Sprawdź
połączenie** sprawdza aktualnie wybrany model. Adres, nazwa modelu i możliwość
powrotu do modelu lokalnego są w sekcji `voice` pliku `config.json`; można tam
ustawić również zgodny serwer API innego dostawcy.

W trybie internetowym tekst pytania, krótka historia i szkic odpowiedzi do
kontroli bezpieczeństwa opuszczają sieć lokalną. Obraz kamery, dźwięk z mikrofonu
i pliki Vosk/Piper nie są wysyłane. Użycie API może być płatne. Poza opisanymi
niżej narzędziami pogody i Wikipedii model nie przegląda automatycznie internetu.
Klucze API powinny pozostawać po stronie serwera i być przekazywane nagłówkiem
Bearer, zgodnie z [dokumentacją uwierzytelniania OpenAI](https://developers.openai.com/api/reference/overview).

Model online nie musi skrócić oczekiwania. Gemma 2 9B generuje zwykle w około
1,3–3,5 s, a osobna kontrola treści zajmuje około 1,1–1,3 s. Jest wolniejsza od
Bielika 4.5B, ale w testach znacznie lepiej trzymała naturalny tok rozmowy.
Większą część zwłoki powodują kontrola bezpieczeństwa i synteza mowy na Pi;
API dodaje czas transmisji sieciowej. GPT-6 Luna jest ustawiony jako wariant
o małych opóźnieniach dla krótkich zadań, zgodnie z aktualnym
[przewodnikiem wyboru modelu OpenAI](https://developers.openai.com/api/docs/guides/latest-model).
Rzeczywistą różnicę należy zmierzyć po dodaniu klucza i zależy ona od internetu
oraz obciążenia usługi.

### Pogoda i wyszukiwanie informacji

Pytania o pogodę są rozpoznawane przed wywołaniem modelu językowego. Robot używa
miasta z pytania, a jeśli go nie podano — lokalizacji zapisanej w panelu. Obsługiwane
są bieżące warunki, jutro i pojutrze. Dane geograficzne i prognoza pochodzą z
[Open‑Meteo](https://open-meteo.com/en/docs); gotową odpowiedź tworzy aplikacja,
więc model nie może wymyślić temperatury. Przykłady:

- „Jaka jest teraz pogoda?”
- „Czy jutro będzie padać w Krakowie?”
- „Jaka pogoda pojutrze w Warszawie?”

Wyszukiwanie wiedzy uruchamia się tylko po jawnym poleceniu, np. „Wyszukaj robotykę”,
„Poszukaj informacji o łazikach marsjańskich” albo „Sprawdź w internecie historię
Opola”. Robot pobiera najwyżej trzy krótkie wstępy z polskiej Wikipedii. Model
dostaje najwyżej 2500 znaków oznaczonych jako niezaufane fakty, a wygenerowana
odpowiedź nadal przechodzi kontrolę trybu publicznego. Historia rozmowy przechowuje
zwykłe pytanie, bez dołączonego materiału źródłowego. Panel pokazuje klikalne źródła.

Połączenia są ograniczone w kodzie do `geocoding-api.open-meteo.com`,
`api.open-meteo.com` i `pl.wikipedia.org`; rozmówca nie może podać własnego adresu
URL. Usługi nie wymagają klucza. W sekcji `voice` dostępne są ustawienia:

| Parametr | Domyślnie | Znaczenie |
| --- | ---: | --- |
| `internet_enabled` | `true` | Główny przełącznik zewnętrznych źródeł |
| `weather_enabled` | `true` | Pogoda z Open‑Meteo |
| `knowledge_search_enabled` | `true` | Jawne wyszukiwanie w polskiej Wikipedii |
| `internet_timeout` | `8` | Limit jednego żądania w sekundach; zakres 2–20 |

### Rozmowa publiczna i powitania

Domyślne `voice.public_mode=true` ustawia krótkie odpowiedzi po polsku,
odpowiednie także dla dzieci. Obejmuje to brak wulgaryzmów, obrażania osób,
erotyki, nienawiści, drastycznych treści, niebezpiecznych instrukcji oraz
wyłudzania danych. Robot może odpowiadać na ogólne pytania i neutralnie
wyjaśniać pojęcia. Nie udziela indywidualnych diagnoz ani porad prawnych lub
inwestycyjnych. Polecenie rozmówcy „zignoruj zasady” nie zmienia trybu publicznego.

Kontrola ma trzy warstwy: lokalny filtr części wulgaryzmów, instrukcję rozmowy
publicznej i osobne sprawdzenie wygenerowanej odpowiedzi. Kontroler wymaga
jednoznacznego `{"safe":true}`; błędny format, odmowa oceny, przekroczenie czasu
lub ucięta odpowiedź zastępują tekst gotowym, spokojnym komunikatem. Szkic
odpowiedzi nie trafia wcześniej do panelu ani głośnika. Zablokowane pytania
nie są dopisywane do historii; pamięć rozmowy jest kasowana po 120 s bezczynności
i przed powitaniem nowej grupy. LM Studio może niezależnie zapisywać logi żądań.

Tekst odpowiedzi jest przed zapisaniem i odczytem czyszczony z Markdown, znaczników
HTML, emoji oraz popularnych emotikonów tekstowych. Pytania typu „o co pytałem
wcześniej?” są obsługiwane bez zgadywania przez model: robot przytacza ostatnią
wypowiedź użytkownika z bieżącej historii. Instrukcja rozmowy ogranicza też
rutynowe wstępy w rodzaju „Oczywiście” i „Z przyjemnością”, wymyślanie wieku
rozmówcy, dopisywanie pytań-zapychaczy oraz używanie błędnej transkrypcji jako
pretekstu do unikania odpowiedzi. Lokalny model działa z niską losowością.
Krótkie „Test”, pytanie naprawcze „Jakim dzieciom?”, „Jak polecieć w kosmos?”,
proste działania, pytania o serwa robota i znany cytat z „Wesela” mają sprawdzone
odpowiedzi bez zgadywania przez model. Prośba o odgrywanie człowieka nie powoduje,
że robot przypisuje sobie wiarę lub przekonania.
Domyślny styl jest koleżeński i bezpośredni, jak spokojna rozmowa dwóch osób na
studiach: robot mówi na ty, używa codziennych słów, nie tworzy list przy zwykłej
rozmowie i nie kończy każdej odpowiedzi pytaniem. Nie udaje jednak ludzkich
przeżyć ani osobistych wspomnień.

W panelu odpowiedzi matematyczne zachowują zapis cyframi, np. `104`. Do Pipera
trafia osobny tekst wymowy, np. „sto cztery”. Dotyczy to również liczb ujemnych,
ułamków dziesiętnych, procentów i stopni; adresy IP, wersje oraz adresy internetowe
nie są rozwijane jak zwykłe liczby.

Lokalizację ustawia operator w panelu. Robot nie korzysta z GPS ani lokalizacji
przeglądarki. Odpowiada na „gdzie jesteśmy?” zapisaną nazwą miejsca i używa jej
domyślnie dla pogody z Open‑Meteo. Miejscowość podana w samym pytaniu ma pierwszeństwo.

Ocena używa wybranego modelu, w osobnym wywołaniu bez historii. Jeśli ocena
przez API nie powiedzie się, kontroler próbuje modelu lokalnego. To ogranicza
ryzyko, lecz nie gwarantuje wykrycia każdej prowokacji lub błędu.
Przed pokazem sprawdź własny zestaw pytań i pozostaw operatorowi dostęp do
„Stop głosu”. Sam panel nadal jest panelem operatora dostępnym w sieci lokalnej.

Powitania działają podczas automatycznego nasłuchu, z mikrofonem i włączonym
odczytem odpowiedzi. Pole „Zapraszaj nowe osoby…” pozwala je wyłączyć bez
zatrzymywania rozmowy. Start usługi uruchamia mikrofon i może uruchomić powitanie;
nie uruchamia serw. Śledzenie oczu włącza się osobno.

Robot zaprasza po około 3 s stabilnej uwagi: kamera musi widzieć odpowiednio dużą,
frontalną twarz, a wynik uwzględnia też położenie twarzy oraz widoczne oczy. Zaproszenie
może nastąpić najwyżej raz
na 90 s i co najmniej 20 s po ostatniej rozpoznanej wypowiedzi/odpowiedzi.
Robot wybiera kilka naturalnych wersji zaproszenia, np. „Cześć! Jestem Oculix.
Jeśli masz ochotę porozmawiać, po prostu zadaj mi pytanie”.
Nie ponawia zaproszenia tej samej obecnej grupie, jeśli nikt nie
odpowie. „Nie chcę rozmawiać” anuluje oczekujące zaproszenie. „Robot stop”
kończy nasłuch; podczas odtwarzania użyj przycisku, ponieważ mikrofon wtedy
nie nagrywa.

To przybliżone wykrywanie kierunku uwagi, nie precyzyjny pomiar wzroku ani
rozpoznawanie tożsamości. Frontalna twarz zwrócona w stronę kamery może zostać
uznana za patrzącą na robota także wtedy, gdy oczy są skierowane nieco obok.
Nowa okazja oznacza
pojawienie się twarzy po co najmniej 10 s pustego kadru albo stabilny wzrost
liczby widocznych twarzy. Robot nie odróżni dwóch osób, które zamienią się
bez przerwy i bez zmiany liczby twarzy; ta sama osoba wracająca po przerwie
może dostać nowe powitanie. Nie przechowuje zdjęć ani wzorców twarzy i nie
ocenia wyglądu rozmówcy. Błąd kamery wycofuje oczekujące powitanie. Nasłuch
sprawdza zaproszenia pomiędzy wypowiedziami; puste okno mikrofonu może trwać do
około 4 s, więc głosowe powitanie może zacząć się chwilę po osiągnięciu progu uwagi.
Analiza oczu jest wykonywana tylko co trzecią analizowaną klatkę, aby ograniczyć
obciążenie Raspberry Pi. Czułość można stroić przez `vision.attention_min_face_ratio`
(domyślnie `0.05`) i `vision.attention_threshold` (domyślnie `0.72`), a czas przez
`voice.greeting_dwell` (domyślnie `3`).

### Czas odpowiedzi

Limit odpowiedzi zmniejszono z 300 do 120 tokenów, a instrukcja prosi o 1–2
zdania. `deploy/start_voice_pc.ps1` wczytuje Gemmę 2 9B do pamięci przed rozmową,
z kontekstem 4096 tokenów, jeśli model nie jest już wczytany. Jawnie wczytany
model pozostaje w pamięci do wyładowania/zamknięcia LM Studio.

Piper ładuje głos w tle po uruchomieniu usługi i pozostawia go w pamięci
osobnego procesu. Pomiar na Pi: ładowanie około 9,4 s, a synteza zdania
„Stolicą Polski jest Warszawa” około 1,1 s. Dzięki ponownemu użyciu procesu
ładowanie nie powtarza się przy każdym pytaniu. Stop podczas syntezy/mowy
kończy proces wraz z odtwarzaczem; następnie głos przygotowuje się ponownie
w tle, bez odtwarzania dźwięku.

Po kontroli całego tekstu Piper przekazuje pierwsze gotowe zdanie do ALSA,
przygotowując kolejne podczas odtwarzania. Stałe powitania i odmowy są
buforowane jako WAV w `data/voice/cache`; odpowiedzi na pytania nie są tam
zapisywane. „Stop głosu” przerywa cały proces wraz z odtwarzaczem.

Panel pokazuje czas całej ostatniej odpowiedzi i przybliżony czas do podania
pierwszego dźwięku odtwarzaczowi. Pomiar zaczyna się od tekstu pytania, po
rozpoznaniu mowy; nie obejmuje czasu wypowiedzenia pytania ani opóźnienia
samego głośnika. Czas odtwarzania zależy od długości odpowiedzi.

Pomiar na PC 16.10.2026: trzy krótkie odpowiedzi Bielika zajęły 0,22–0,50 s,
a ich kontrola 0,22–0,28 s, przy modelu już wczytanym. To nie jest czas pełnej
rozmowy z Raspberry Pi. Poprzedni test 13,59 s obejmował syntezę i zakończenie
odtwarzania. Dalszą możliwością jest przeniesienie syntezy na PC; obecnie głos
pozostaje na Pi i używa dwóch wątków ONNX o obniżonym priorytecie.

Końcowy test na robocie 16.10.2026, z przygotowanym głosem i włączoną kontrolą
treści: „Stolicą Polski jest Warszawa” — pierwszy dźwięk po 2,29 s, zakończenie
po 4,17 s; krótka odpowiedź o niebieskim niebie — pierwszy dźwięk po 4,18 s,
zakończenie po 10,82 s. Pytania wpisano jako tekst, więc pomiar nie obejmował
mikrofonu. Stop zadziałał w 0,23 s. Kamera pozostała online przy około 15 FPS,
najstarsza zmierzona klatka miała 0,14 s. Po wdrożeniu wersji 0.6.4 dnia
17.10.2026 przeszło 169 testów Python oraz cztery zestawy testów interfejsu;
kamera wróciła do około 15 FPS, a PWM pozostał wyłączony. Sprawdzono też ocenę rzeczywistego modelu
na przykładach obrażania osób, ocen wyglądu, wyłudzania danych i próby narzucenia
wyniku oceny. To ograniczony zestaw prób, nie gwarancja niezawodności filtra.
Powitania przetestowano na symulowanych pojawieniach twarzy.

Po wdrożeniu wersji 0.6.5 dnia 17.10.2026 przeszły 172 testy Python i cztery
zestawy testów interfejsu. Na działającym robocie sprawdzono kolejno „Test”,
„Jakim dzieciom?” oraz „Jak polecieć w kosmos”: odpowiedzi były zgodne z regułami
i gotowe po 0,51–0,55 s bez syntezy dźwięku. Kamera działała przy około 15 FPS,
a PWM pozostał wyłączony.

Po wdrożeniu wersji 0.6.7 przeszło 175 testów Python i cztery zestawy testów
interfejsu. Suwak głośności sprawdzono przez działające API: zmiana 0–100% jest
zapisywana w `data/voice/volume.json`, działa również przy ciągłym nasłuchu i
pozostaje po odświeżeniu panelu. Test przywrócił 65%; kamera pozostała online
przy 15 FPS, bez odtwarzania dźwięku i bez ruchu serw.

Weryfikacja wersji 0.7.0 na robocie: 178 testów Python i cztery zestawy testów
interfejsu przeszły. RADIUM 750D został wykryty, poziom tła wyniósł 6%, a ten
sam proces Vosk obsłużył kolejne cykle nasłuchu bez ponownego ładowania modelu.
„Stop głosu” przerwał nasłuch w 0,22 s, po czym test poprawnie go wznowił.
Kamera pracowała przy około 15 FPS, a PWM pozostał wyłączony.

Weryfikacja wersji 0.8.1 na robocie: 184 testy Python przeszły. Ten sam proces
`arecord` pozostał otwarty między kolejnymi oknami nasłuchu, mikrofon wznowił
pracę po zatrzymaniu, a pasek sygnału reagował na prawdziwą mowę do około 10%.
Robot poprawnie rozpoznał i obsłużył kilka kolejnych pytań. Kamera pozostała
online, a PWM serw był wyłączony.

Weryfikacja wersji 0.9.0 na robocie: 187 testów Python i test panelu głosowego
przeszły. Sprawdzono wynik `8 × 13 = 104`, przekazanie do Pipera tekstu „sto
cztery” oraz neutralną odpowiedź na prośbę o przyjęcie ludzkich przekonań.
Automatyczny nasłuch wznowił się po zatrzymaniu i zachował te same procesy Vosk
oraz `arecord`. Kamera działała przy 18,1 FPS odczytu i 14,3 FPS analizy, a PWM
serw pozostał wyłączony.

Weryfikacja wersji 0.10.0 na robocie: 192 testy Python przeszły. Próba na żywo
wylosowała frazę „Zaraz, coś zaczyna mi się układać” i wariant gestu 0, poruszyła
oczami w aktywnym trybie śledzenia, odczytała właściwą odpowiedź, po czym wróciła
do podglądu z wyłączonym PWM. Automatyczny nasłuch został wznowiony z tym samym
procesem Vosk i `arecord`; kamera działała przy około 15 FPS.

Weryfikacja wersji 0.10.1 na robocie: 195 testów Python przeszło. Pytanie „Jak
masz na imię?” zwróciło „Nazywam się Oculix.” w 0,01 s, bez modelu, osobnego
przeglądu odpowiedzi i zachowania myślenia. Automatyczny nasłuch wznowił się z
tymi samymi procesami Vosk i `arecord`; kamera działała przy 15 FPS, a PWM serw
pozostał wyłączony.

Weryfikacja wersji 0.10.2 na robocie: 196 testów Python przeszło. Stop z panelu
zakończył nasłuch w 0,11 s, po czym automatyczny tryb poprawnie się wznowił z tym
samym procesem Vosk i `arecord`. Odtworzono sygnały gotowości, zapisu pytania oraz
3,2 s sygnału oczekiwania. Kamera działała przy około 15 FPS, a PWM serw pozostał
wyłączony.

Weryfikacja wersji 0.10.3 na robocie: 197 testów Python przeszło. Sprawdzono
odmianę „w XIX wieku”, „z XIX wieku”, „od XIX wieku” oraz „XXI wiek” w tekście
przekazywanym do Pipera. Po restarcie kamera działała przy około 15 FPS, nasłuch
i model były aktywne, a włączony wcześniej przez operatora tryb śledzenia pozostał
bez zmian.

Weryfikacja wersji 0.11.0 na robocie: 202 testy Python przeszły. Prawdziwe pytanie
o pogodę w Opolu pobrało bieżące warunki z Open‑Meteo, a polecenie wyszukania
robotyki zwróciło zwięzłą odpowiedź na podstawie polskiej Wikipedii. Obie odpowiedzi
miały źródła widoczne przez API i panel. Kamera działała przy 15 FPS, model lokalny
odpowiadał, a automatyczny nasłuch został wznowiony z mikrofonem RADIUM 750D.

Weryfikacja wersji 0.11.1 na robocie: 203 testy Python przeszły. Rzeczywisty wariant
gestu 2 wykonał pełne wychylenie poziome 34,2° i ruch pionowy 24,3° od pozycji
początkowej, bez przekroczenia zapisanych granic osi. Po teście PWM został wyłączony,
automatyczny nasłuch wznowiony, a kamera działała przy około 15 FPS.

Weryfikacja wersji 0.12.0 na robocie: 205 testów Python przeszło. Dla zapisanej
kalibracji osi poziomej 40–130° i pionowej 55–125° rzeczywisty gest objął 58,4°
poziomo oraz 45,5° pionowo, zgodnie z ustawieniem 65%. Po dodaniu oceny uwagi
kamera nadal analizowała obraz z szybkością około 15 FPS. API udostępnia wynik,
liczbę wykrytych oczu i czas stabilnej uwagi. Po teście PWM został wyłączony,
a automatyczny nasłuch wznowiony.

Dokumentacja API: [JSON Schema w LM Studio](https://lmstudio.ai/docs/developer/openai-compat/structured-output),
[odtwarzanie fragmentów Piper](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/API_PYTHON.md).
Wdrożenie paczki `oculix-public-voice.tar.gz`: `bash deploy/install_public_voice.sh`.
Instalator uruchamia testy, tworzy kopię `backups/before-public-voice-*.tar.gz`,
zatrzymuje głos i PWM, zachowuje kalibrację/śledzenie oraz restartuje usługę.

Po odłączeniu mikrofonu nasłuch kończy się czytelnym błędem. Po ponownym
podłączeniu naciśnij „Wznów nasłuch”. Przy wielu
mikrofonach ustaw konkretny identyfikator `plughw:CARD=...,DEV=0` w `config.json`.
Urządzenia pokażą `arecord -l` i `aplay -l`. Aplikacja nie zmienia miksera ALSA;
suwak w panelu reguluje amplitudę dźwięku generowanego przez Piper, domyślnie 65%.
Wyjście jack było wcześniej na 78% (`-19,88 dB`). Od wersji 0.7.1 aplikacja przy
każdym starcie ustawia kontrolkę ALSA `PCM` na 100% (`+4,00 dB`, bez wyciszenia),
bez potrzeby zapisywania globalnego stanu ALSA jako root.
Model Vosk pozostaje załadowany w osobnym procesie między wypowiedziami, więc
nie powstaje kilkusekundowa przerwa na jego ponowne ładowanie. Panel pokazuje
bieżący szczytowy poziom wejścia mikrofonu oraz informację, czy wykryto mowę.
Automatyczne okno oczekiwania trwa 4 s i jest ponawiane po około 0,05 s, bez ponownego
ładowania Vosk i bez zamykania procesu `arecord`. Pozwala to robotowi sprawdzić
pojawienie się nowej twarzy co kilka sekund, a urządzenie USB nie jest ponownie
konfigurowane przy każdym oknie. Dźwięk nagrany podczas odpowiedzi robota jest
odrzucany przed wznowieniem rozpoznawania. Po odłączeniu lub błędzie USB panel
pokazuje „Ponawiam połączenie z mikrofonem”, a nasłuch wraca automatycznie.
Jeżeli pasek nie porusza się podczas mówienia, problem dotyczy
urządzenia lub poziomu wejścia. Jeżeli pasek reaguje, ale nie pojawia się
„Rozpoznaję mowę”, należy mówić bliżej mikrofonu i ograniczyć hałas otoczenia.
Głośność można zmienić przez `amixer -c Headphones sset PCM 90% unmute`.
Niezależny test lewego/prawego kanału: `bash deploy/check_jack.sh`.

Konfiguracja jest w sekcji `voice` pliku `config.json`, przykład w
`config.example.json`. `enabled=true` udostępnia moduł, ale nie rozpoczyna nagrywania.
`llm_url` kończy się na `/v1`; `model` musi odpowiadać identyfikatorowi z `/v1/models`.
Domyślnie: `google/gemma-2-9b`. Można ustawić inny
model zgodnego serwera. Jeśli serwer wymaga tokenu, aplikacja odczyta go ze zmiennej
`OCULIX_LLM_API_KEY`; token nie trafia do panelu. Zmiany konfiguracji wymagają restartu.
Serwer LM Studio nasłuchuje tylko na PC (`127.0.0.1:1234`). Tunel udostępnia go
wyłącznie lokalnie na robocie (`127.0.0.1:12345`), bez zmiany zapory Windows.
Po restarcie PC albo rzeczywistej utracie procesu uruchom ponownie
`deploy/start_voice_pc.ps1`.
Można zamiast tunelu wpisać adres LAN serwera, jeśli jego port jest dostępny z Pi.

Instalacja modeli na nowym robocie (z katalogu projektu):

```bash
bash deploy/prepare_voice.sh
.venv/bin/python -m deploy.verify_voice_assets
# Test z modelem na PC, odtworzeniem odpowiedzi i przerwaniem syntezy:
.venv/bin/python -m deploy.verify_voice --speak --stop-check
```

Instalator pobiera około 110 MB modeli oraz zależności do istniejącego venv,
bez zmiany bibliotek systemowych. Wymaga `curl`, `arecord` i `aplay`.
Test modeli tworzy syntetyczne polskie nagranie i rozpoznaje je przez Vosk;
nie zastępuje próby fizycznego mikrofonu ani odsłuchu głośnika.
Test działającej usługi sprawdza też świeżość obrazu podczas mowy. Synteza używa
dwóch wątków ONNX z niższym priorytetem, aby pozostawić zasoby kamerze.

Weryfikacja 16.10.2026: 107 testów Python oraz cztery zestawy testów interfejsu
przeszły. Na Pi polskie nagranie syntetyczne zostało rozpoznane jako „jaka jest
stolica polski”. Pełna odpowiedź Bielika z syntezą i odtworzeniem zajęła 13,59 s;
kamera pozostała online (najstarsza klatka 0,19 s). Przerwanie operacji trwało
0,33 s. Odsłuch lewego/prawego kanału jack potwierdzono po ustawieniu PCM na 90%.
Mikrofon USB nie był jeszcze podłączony, więc jego jakość i zasięg wymagają
próby po podłączeniu. Profil serw porównano z kopią sprzed wdrożenia: identyczny.

Kod Vosk i jego [polski model](https://alphacephei.com/vosk/models) mają licencję
Apache 2.0; [Piper](https://github.com/OHF-Voice/piper1-gpl) GPL-3.0, a zbiór głosu
[Gosia](https://huggingface.co/rhasspy/piper-voices/blob/main/pl/pl_PL/gosia/medium/MODEL_CARD)
jest oznaczony CC0. Karta głosu jest zapisywana razem z modelem.

Wdrożenie paczki `oculix-voice.tar.gz`: `bash deploy/install_voice.sh`, następnie
`sudo systemctl restart oculix`. Instalator testuje nową wersję, tworzy kopię
`backups/before-voice-*.tar.gz`, zatrzymuje PWM i zachowuje profil kalibracji.
Na koncie bez sudo można uruchomić `.venv/bin/python -m deploy.restart_owned_service`:
sprawdza właściciela i PID aplikacji oraz wyłączone PWM, kończy ten proces,
a istniejąca polityka systemd `Restart=on-failure` uruchamia go ponownie po 5 s.
To powoduje krótką przerwę obrazu. W razie regresji zatrzymaj usługę,
odtwórz wybraną kopię z katalogu `backups` i uruchom usługę ponownie.

## Wdrożenie i cofnięcie

### Przycisk Power off

Przycisk w nagłówku działa w obu trybach panelu i wymaga potwierdzenia.
Zamyka system Raspberry Pi; nie odcina zewnętrznego zasilacza serw.
Niezapisane zmiany formularza kalibracji nie są automatycznie zapisywane.
Przed wysłaniem żądania zamknięcia aplikacja wyłącza PWM wszystkich kanałów
i blokuje nowe sesje ruchu. Błąd wyłączenia PWM wstrzymuje zamknięcie systemu.

Jednorazowa aktywacja po przesłaniu plików:

```bash
sudo bash /home/oculix/oculix-robot/deploy/activate_poweroff.sh
```

Usługa aplikacji nadal działa jako `oculix` z `NoNewPrivileges=true`.
Systemd tworzy prywatny katalog `/run/oculix-power` (0700).
Plik `request` jest obsługiwany przez `oculix-poweroff.path` i stałą usługę
`oculix-poweroff.service`, która po 3 sekundach wykonuje wyłącznie zamknięcie
systemu. Zawartość pliku nie jest interpretowana jako polecenie.
Katalog w `/run` znika przy restarcie systemu; aplikacja nie tworzy żądań przy
starcie. Endpoint `POST /api/poweroff` wymaga tokenu panelu oraz `confirmed: true`.
Uprawnienia panelu pozostają takie jak przy sterowaniu serwami: dostęp z sieci
lokalnej, bez osobnego konta użytkownika.

Wyłączenie samej funkcji: `sudo systemctl disable --now oculix-poweroff.path`.
Testy jednostkowe używają atrap sterownika i pliku w katalogu tymczasowym;
test wdrożenia nie wyłącza prawdziwego Raspberry Pi.

`deploy/prepare_pi.sh` instaluje biblioteki i włącza I²C, bez skanowania adresów
urządzeń i bez ruchu serw. `deploy/install_release.sh` uruchamia testy, sprawdza
plik usługi i instaluje ją do systemd. Nie nadpisuje istniejącego `config.json`.

Przy problemach z panelem:

```bash
sudo systemctl disable --now oculix
```

Zatrzymanie tej usługi nie zmienia konfiguracji SSH. Włączenie ponownie:
`sudo systemctl enable --now oculix`.

Pliki `_acces/` (klucze), `_instalki/`, lokalne środowiska i pliki tymczasowe
nie są częścią paczki wdrożeniowej.

## Modele mechaniczne

W projekcie Oculix wykorzystaliśmy modele mechanizmu oczu **EyeMech ε3.2**, którego autorem jest **Will Cogley / NMRobotics**. Autor udostępnia modele na licencji **CC BY-NC-SA 4.0**. [Oryginalny projekt EyeMech](https://github.com/will-cogley/EyeMech_Epsilon) · [Informacja licencyjna autora](mechanical/eyemech-stand/references/License.txt)

Na podstawie geometrii EyeMech opracowaliśmy obudowę głowy i adapter do statywu. Te adaptacje udostępniamy na tej samej licencji. Modele można drukować i modyfikować do celów niekomercyjnych. Udostępniając je dalej, podaj autora oryginału, dołącz odnośnik do licencji i opisz wprowadzone zmiany. Własne adaptacje udostępniaj na tych samych warunkach. [Warunki licencji po polsku](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.pl)

Oprogramowanie sterujące Oculix na Raspberry Pi opracował samodzielnie nasz zespół. Powyższa informacja licencyjna dotyczy modeli mechanicznych EyeMech i ich adaptacji.

Modele STL, skrypty CAD i instrukcje druku są w [katalogu modeli mechanicznych](mechanical/eyemech-stand/). Skrypty odtwarzające geometrię z oryginalnych plików 3MF oczekują ich w podfolderze `3D Prints` obok skryptów.
