# Artefakt zur Masterarbeit „Ereignisbasierte Entscheidungsunterstützung im Rohstoffeinkauf mit Sprachmodellen“

Technische Universität Berlin, Fakultät VII, Fachgebiet Digital Service Engineering.

Dieses Repository enthält das Artefakt der Masterarbeit. Verweise auf Kapitel und Anhänge meinen die Arbeit (PDF).

## Zweck und Grenze

Das Artefakt ist eine retrospektive Entscheidungsgrundlage im Rohstoffeinkauf. Es ordnet einen Nachrichtentext zu OPEC+-Förderentscheidungen einer von vier Klassen zu (Erhöhung, Senkung, Beibehaltung, nicht entscheidungsrelevant) und verknüpft die Klasse mit dem geprüften Evidenzstatus, den die Event Study der Arbeit für diese Klasse ergeben hat. Eine Effektangabe zum historischen Preiseffekt gibt es nur bei Status „nachweisbar“ (Kapitel „Das Artefakt“; Ergebnisse der Event Study im Kapitel „Ergebnisse“).

Das Artefakt ist **keine Preisprognose**. Zu einer Richtungsklasse gibt es höchstens Evidenz über die früheren Ereignisse dieser Klasse, und die Ausgabe trägt dazu den festen Hinweis: „Retrospektive Evidenz über die früheren Ereignisse dieser Klasse (Brent-Futures), keine Prognose für die vorliegende Meldung.“ Zur vierten Klasse gibt das Artefakt nur die Klasse aus.

## Dateien

| Datei | Inhalt |
| --- | --- |
| `artifact/artefakt.py` | Klassifikation, Prüfung der Antwort, Verknüpfung mit der Wissensbasis, Enthaltung, Lauf mit Protokoll |
| `artifact/config.json` | Modell `claude-sonnet-5`, Denkphase abgeschaltet, `max_tokens` 32, keine Sampling-Parameter |
| `artifact/prompt_primaer.md`, `prompt_variante_b.md`, `prompt_variante_c.md` | Prompt der primären Variante und der beiden Formatvarianten |
| `artifact/beispiele.json` | Zwölf Beispiele für den Prompt, hier als Strukturfassung ohne Texte |
| `artifact/wissensbasis.json` | Kennzahlen und Evidenzstatus je Richtungsklasse |
| `artifact/tests/test_artefakt.py` | Tests mit Attrappe, ohne Netz |

Kommentare im Code und die Hinweisfelder der JSON-Dateien enthalten interne Kennungen und Vermerke aus der Entwicklung vor der Festschreibung. Sie verweisen auf Dokumente und Ordner des Arbeitsrepositorys, in dem die Arbeit entstand; auch „README“ in Kommentaren meint das dortige Dokument. Sie liegen hier nicht bei. `artefakt.py`, `config.json`, die drei Prompts und `wissensbasis.json` sind unverändert die Dateien der Läufe der Arbeit.

## Voraussetzungen und Aufruf

Python 3 (getestet mit 3.12). Tests und alles außer dem echten Aufruf brauchen nur die Standardbibliothek. Der echte Aufruf braucht das Paket `anthropic` und einen API-Schlüssel in der Umgebungsvariable `ANTHROPIC_API_KEY`. Kein Schlüssel liegt im Repository.

```
python3 artifact/artefakt.py --eingabe EINGABE.jsonl --lauf 1
```

Die Eingabe ist eine JSONL-Datei, eine Zeile je Text: `{"kennung": "...", "text": "..."}`. Weitere Argumente sind `--prompt DATEI` (Standard: `prompt_primaer.md`) und `--ausgabe-ordner` (Standard: `artifact/laeufe`). Jeder Lauf schreibt in einen neuen Ordner `<UTC-Zeit>_lauf<N>` die Dateien `ergebnisse.jsonl` und `manifest.json` (mit Prüfsummen der verwendeten Dateien). Ein Text wird nach dem 3.000. Wort abgeschnitten.

## Beispiele ohne Texte

Die zwölf Beispieltexte sind Artikel Dritter und liegen deshalb nicht im Repository. `beispiele.json` enthält je Beispiel nur `klasse`, `quelle` (`url_sha256`, Prüfsumme der Artikeladresse), `text_sha256` (SHA-256 des Beispieltextes) und `platzhalter: true`. Die Datei selbst trägt ebenfalls `platzhalter: true`. Ein echter Aufruf bricht damit vor jeder Sendung ab.

Ein Neulauf braucht die Originaldatei `beispiele.json` mit den Texten (Feld `text` je Beispiel). Jeden Text prüft `text_sha256` einzeln, die ganze Originaldatei die Prüfsumme (siehe unten).

Auswahlregel: Je Klasse drei Beispiele aus dem Entwicklungsteil der Arbeit, keines aus dem Testteil. Je Klasse passt ein Beispiel im Vokabular zur Klasse, zwei weisen im Vokabular auf eine andere Klasse oder sind gemischt. Für jedes der zwölf Beispiele wurde der erste Kandidat in einer festen Reihenfolge nach Prüfsumme der Artikeladresse gewählt, dessen Klasse nach dem Leitfaden für die Artikelkodierung (Anhang A.6) eindeutig ist, höchstens einer je Ereignis (die Beispiele der vierten Klasse stammen aus Fenstern ohne Ereignis). Es ist keine Zufallsziehung, und Ausgaben des Klassifikators gingen nicht ein. Der Prompt führt alle zwölf in einer Reihenfolge, die in allen drei Promptdateien gleich ist und nach einer Prüfsumme der Quelle ordnet (Anhang A.7).

## Wissensbasis und Evidenzstatus

`wissensbasis.json` hat je Richtungsklasse einen Eintrag: Fallzahl, Evidenzstatus, gegebenenfalls einen Grund und, für die Ausgabe bei Status „nachweisbar“, Richtung, p-Wert sowie Mittel und Streuung der kumulierten abnormalen Rendite. Dazu führt die Datei Kennzahlen der Tests (Zahl der Ereignisse je Modell, Vorzeichen und p-Wert im mittelwertbereinigten Modell). Die vierte Klasse hat keinen Eintrag. Die Werte stammen aus der Event Study an Brent-Futures, nur Aggregate, keine Kurswerte.

In dieser Instanz hat keine Klasse den Status „nachweisbar“:

| Klasse | Ereignisse | Status |
| --- | --- | --- |
| Erhöhung | 28 | nicht nachweisbar |
| Senkung | 8 | unzureichende Datenlage |
| Beibehaltung | 9 | unzureichende Datenlage |

Die Ausgabe enthält sich deshalb bei jeder Richtungsklasse einer Aussage über den Einfluss und nennt Klasse, Status, Grund, Fallzahl und den festen Hinweis zur Rahmung, aber keine Effektangabe. „Nicht nachweisbar“ heißt nicht, dass kein Einfluss besteht (Kapitel „Das Artefakt“, Abschnitt zu Wissensbasis, Enthaltung und Ausgabe).

## Tests

```
python3 -m unittest discover -s artifact/tests -v
```

Die Tests laufen mit einer Attrappe anstelle des Modells, ohne Netz und ohne das Paket `anthropic`. Meldungen und Zahlen darin sind ausgedacht. Geprüft werden Textbegrenzung, Antwortprüfung, Verknüpfung und Enthaltung je Evidenzstatus, die Platzhaltersperre und das Manifest.

## Festschreibung

Prompt, Beispiele und Aufrufkonfiguration sind seit dem 1. Dezember 2026 festgeschrieben (Anhang A.7). SHA-256 der festgeschriebenen Dateien:

```
prompt_primaer.md      bf21a0d6cbe37fc790a2867770309e86cffb6e039f3f013e863c41f4d2c2bea7
prompt_variante_b.md   8f7f43eb711d77ccc12a749cf03e7d0b6f741d6200b48b1b2353cc5e17845359
prompt_variante_c.md   7b9e4a239d6414e04e95e95aafe9432b25e27fad31ec18e7014e2cf5ccb058c9
config.json            6630974ac57e2fe13478da79ae8602d7be8cbf8bfd7df5f520301b87d1ec6f26
beispiele.json         bc88c8de9e5459d730e12be7414ceaca1abf288f28a767a34d43c79c9edd409c
artefakt.py            5d4179a207ab362ab23b85dc7c43d2c4be328d38da438896b8799bd7a7574422
```

Der Wert für `beispiele.json` gilt für die Originaldatei mit den Texten. Die Strukturfassung in diesem Repository hat eine andere Prüfsumme.

Wissensbasis der Läufe, nicht Teil der Festschreibung:

```
wissensbasis.json      24de20e6e141725f8bdb8d280cb36afe8974e796bb6dbce5fdff23b6f00a77d7
```

Alle Läufe der Arbeit verwendeten sie.

## Lizenz

Alle Rechte vorbehalten.
