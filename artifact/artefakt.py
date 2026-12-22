"""Artefakt: Nachrichtentext -> eine von vier Klassen -> Evidenzangabe oder Enthaltung.

Setzt um, was in knowledge/decisions.md und knowledge/argumentation/60-artefaktentwicklung.md
(Entwurf 60, 6.1 bis 6.4) festgelegt ist. Eigene Wahlen sind mit VORLAEUFIG gekennzeichnet.

Aufruf (echter Lauf, erst nach Freigabe, siehe README):
    op run --env-file artifact/.op.env -- python3 artifact/artefakt.py \
        --eingabe EINGABE.jsonl --lauf 1 [--prompt ...] [--ausgabe-ordner ...]

Die Eingabedatei ist stets ein ausdrückliches Argument; nirgends steht ein Pfad auf data/,
Siegelordner oder Annotationsdateien. Eingabezeile: {"kennung": "...", "text": "..."}.
"""

import argparse
import hashlib
import json
import re
import sys
import time
from functools import partial
from datetime import datetime, timezone
from pathlib import Path

# Sperre echter Modellaufrufe (Muster WAYBACK_FREIGEGEBEN). Nur der Nutzer setzt sie auf True.
ECHTER_AUFRUF_FREIGEGEBEN = True

HIER = Path(__file__).resolve().parent

# VORLAEUFIG: Bezeichner der Klassen = deutsche Namen aus Entwurf 60, 6.2-1. decisions.md legt
# keine maschinellen Bezeichner fest. Verglichen wird nach Entfernen von Leerraum, ohne
# Gross-/Kleinschreibung (O6-2, decisions.md Z. 11815-11819).
RICHTUNGSKLASSEN = ("Erhöhung", "Senkung", "Beibehaltung")
VIERTE_KLASSE = "nicht entscheidungsrelevant"
KLASSEN = RICHTUNGSKLASSEN + (VIERTE_KLASSE,)

# Rahmung A1 (Entwurf 60, Aussagegrenzen) als fester Bestandteil der Ausgabe zu Richtungsklassen;
# VORLAEUFIG nur dort (OF-3 offen, Empfehlung dort: nein fuer die vierte Klasse). A3: "Brent-Futures".
RAHMUNG_A1 = ("Retrospektive Evidenz über die früheren Ereignisse dieser Klasse "
              "(Brent-Futures), keine Prognose für die vorliegende Meldung.")

# OF-1 (Textteil der Eingabe), VORLAEUFIG: Eingabe ist der Artikeltext so, wie ihn die Annotatoren sehen
# (Textdatei des Abrufs, im Annotationspaket unveraendert), ohne Titelfeld; hoechstens MAX_WOERTER Woerter
# (Zaehlung wie texte_abruf.py: Leerraum trennt), danach am Wortende abgeschnitten, ohne Kennzeichnung im
# Text. Die Kuerzung steht je Ergebniszeile (gekuerzt, woerter_eingabe). Gilt auch fuer die Beispiele.
MAX_WOERTER = 3000


# --- Hilfen ---------------------------------------------------------------------------

def begrenze_text(text):
    """OF-1: Rueckgabe (Text, gekuerzt, Zahl der Woerter des Originals). Ungekuerzter Text bleibt unveraendert."""
    woerter = list(re.finditer(r"\S+", text))
    if len(woerter) <= MAX_WOERTER:
        return text, False, len(woerter)
    return text[:woerter[MAX_WOERTER - 1].end()], True, len(woerter)


def sha256_datei(pfad):
    return hashlib.sha256(Path(pfad).read_bytes()).hexdigest()


def lade_json(pfad):
    return json.loads(Path(pfad).read_text(encoding="utf-8"))


def prompt_ist_platzhalter(pfad):
    erste = Path(pfad).read_text(encoding="utf-8").lstrip().splitlines()[:1]
    return bool(erste) and erste[0].strip() == "[PLATZHALTER]"


def platzhalter_gruende(config, prompt_pfad, beispiele, wissensbasis):
    """Welche Dateien noch Platzhalter sind (maschinell am Marker erkennbar)."""
    gruende = []
    if config.get("platzhalter"):
        gruende.append("config.json")
    if prompt_ist_platzhalter(prompt_pfad):
        gruende.append(Path(prompt_pfad).name)
    if beispiele.get("platzhalter"):
        gruende.append("beispiele.json")
    if wissensbasis.get("platzhalter"):
        gruende.append("wissensbasis.json")
    return gruende


# --- Schritt 3: Klassifikation und Ausgabeprüfung -------------------------------------

def systemtext(prompt_pfad, beispiele):
    """System-Prompt = Prompt-Datei. Darstellung und Stellung der Few-Shot-Beispiele stehen in der
    Prompt-Datei (Oberflaechenmerkmale, die N11 variiert, Entwurf 60, 6.2-10): ein Block
    [BEISPIELE] ... [/BEISPIELE] mit den Platzhaltern {text} und {klasse}, je Beispiel einmal
    eingesetzt (getrennt durch eine Leerzeile) und an der Stelle des Blocks eingefuegt."""
    roh = Path(prompt_pfad).read_text(encoding="utf-8").rstrip()
    m = re.search(r"\[BEISPIELE\]\n(.*?)\n\[/BEISPIELE\]", roh, re.S)
    if m is None:
        if beispiele.get("beispiele"):
            raise SystemExit("Abbruch: Beispiele vorhanden, aber kein [BEISPIELE]-Block in der Prompt-Datei.")
        return roh
    teile = [m.group(1).replace("{text}", begrenze_text(b["text"])[0]).replace("{klasse}", b["klasse"])
             for b in beispiele.get("beispiele", [])]
    return (roh[:m.start()] + "\n\n".join(teile) + roh[m.end():]).strip()


def anthropic_aufruf(system, nachrichten, modell, max_tokens, thinking):
    """Der eine Adapter (GP5): modellaufruf(system, nachrichten) -> {"text", "eingabe_token", "ausgabe_token",
    "modell_antwort"} (ein reiner str ist zulaessig; Token und Modell dann null; die Zuordnung nutzt nur `text`).
    Anbieterspezifisch sind der Aufruf selbst, der Modellbezeichner und die abgeschaltete Denkphase. Den Aufruf
    uebernimmt eine Funktion, die bei einem Wechsel des Anbieters zu ersetzen ist (GP5). Modellbezeichner und
    Einstellung der Denkphase stehen in der Aufrufkonfiguration (config.json); lauf() bindet modell, max_tokens und
    thinking per partial.
    Schluessel implizit aus ANTHROPIC_API_KEY. Keine Sampling-Parameter.
    max_retries=0: kein automatischer Wiederholungsversuch (O6-2: nicht wiederholt)."""
    import anthropic
    client = anthropic.Anthropic(max_retries=0)
    antwort = client.messages.create(
        model=modell, max_tokens=max_tokens, system=system,
        thinking={"type": thinking},  # decisions.md Z. 11793-11795
        messages=nachrichten,
    )
    u = getattr(antwort, "usage", None)
    return {"text": "".join(b.text for b in antwort.content if getattr(b, "type", None) == "text"),
            "eingabe_token": getattr(u, "input_tokens", None), "ausgabe_token": getattr(u, "output_tokens", None),
            "modell_antwort": getattr(antwort, "model", None)}


def pruefe_ausgabe(rohausgabe):
    """O6-2: genau eine Klassenbezeichnung, nach Entfernen von Leerraum, ohne Gross-/Kleinschreibung.
    Rueckgabe: Klasse oder None (= nicht auswertbar). Kein Reparieren."""
    ist = "".join(rohausgabe.split()).casefold()
    for klasse in KLASSEN:
        if ist == "".join(klasse.split()).casefold():
            return klasse
    return None


# --- Schritte 4 und 5: Verknüpfung, Enthaltung ----------------------------------------

def verknuepfe(klasse, wissensbasis):
    """Deterministische Verknuepfung (Entwurf 60, 6.3-2, 6.3-3, 6.3-6)."""
    if klasse == VIERTE_KLASSE:  # GP4: eigene Kategorie, kein Zugriff auf die Wissensbasis
        return {"klasse": klasse, "evidenz": None}
    if wissensbasis.get("platzhalter"):
        return {"klasse": klasse, "wissensbasis_platzhalter": True,
                "hinweis": "PLATZHALTER-WISSENSBASIS: keine Evidenzangabe, kein Ergebnis."}
    e = wissensbasis["eintraege"][klasse]
    status = e["evidenzstatus"]  # steht mit der Wissensbasis fest (6.1-4), nicht zur Laufzeit
    # Reihenfolge nach 6.3-3: (1) Klasse, (2) Status, (3) Richtung, (4) Fallzahl und p-Wert,
    # (5) Mittel und Streuung (nur als Paar, GP3); Rahmung A1 (6.3-7) als fester Bestandteil zuletzt.
    aus = {"klasse": klasse, "evidenzstatus": status}
    if status == "nachweisbar":
        # M1: `vorzeichen` ist "+", "-" oder "nicht eindeutig" (Wissensbasis, bei abweichendem Vorzeichen
        # von CAR und BMP); der Wert wird unveraendert als Richtung ausgegeben, der Status bleibt.
        aus.update({"richtung": e["vorzeichen"], "n_ereignisse": e["n_ereignisse"], "p_wert": e["p_wert"],
                    "mittel_car": e["mittel_car"], "sd_car": e["sd_car"]})
    else:
        if e.get("grund"):
            aus["grund"] = e["grund"]  # z. B. "modellabhängig"
        aus["n_ereignisse"] = e["n_ereignisse"]  # auch ohne "nachweisbar" (6.3-6)
    aus["rahmung"] = RAHMUNG_A1
    return aus


# --- Lauf und Protokoll ---------------------------------------------------------------

def lese_eingabe(pfad):
    zeilen = []
    for z in Path(pfad).read_text(encoding="utf-8").splitlines():
        if z.strip():
            d = json.loads(z)
            zeilen.append({"kennung": d["kennung"], "text": d["text"]})
    return zeilen


def lauf(eingabe_pfad, lauf_nr, ausgabe_basis, prompt_pfad=None, config_pfad=None,
         beispiele_pfad=None, wissensbasis_pfad=None, modellaufruf=None):
    """Ein Lauf. modellaufruf(system, nachrichten) -> Ergebnisobjekt (dict, siehe anthropic_aufruf) oder str.
    modellaufruf=None heisst echter Aufruf: dann Freigabeschalter und Platzhalterpruefung."""
    prompt_pfad = Path(prompt_pfad or HIER / "prompt_primaer.md")
    config_pfad = Path(config_pfad or HIER / "config.json")
    beispiele_pfad = Path(beispiele_pfad or HIER / "beispiele.json")
    wissensbasis_pfad = Path(wissensbasis_pfad or HIER / "wissensbasis.json")
    config, beispiele, wissen = lade_json(config_pfad), lade_json(beispiele_pfad), lade_json(wissensbasis_pfad)
    platzhalter = platzhalter_gruende(config, prompt_pfad, beispiele, wissen)

    echt = modellaufruf is None
    if echt:
        # Vor jeder Sendung. VORLAEUFIG: keine eigene Einfrierregel (OF-2 offen); die minimale
        # Sperre ist: Platzhalter in Config, Prompt oder Beispielen => verweigert. Die
        # Wissensbasis sperrt den Lauf nicht (Entwicklung braucht nur die Klassifikation);
        # ihr Platzhalter steht in jeder Ergebniszeile und im Manifest.
        if not ECHTER_AUFRUF_FREIGEGEBEN:
            raise SystemExit("Abbruch: echte Modellaufrufe sind gesperrt "
                             "(ECHTER_AUFRUF_FREIGEGEBEN = False in artefakt.py). Nichts gesendet.")
        sperrend = [g for g in platzhalter if g != "wissensbasis.json"]
        if sperrend:
            raise SystemExit("Abbruch: Platzhalter noch nicht ersetzt: " + ", ".join(sperrend)
                             + ". Nichts gesendet.")
        modellaufruf = partial(anthropic_aufruf, modell=config["modell"],
                               max_tokens=config["max_tokens"], thinking=config["thinking"])

    eingabe = lese_eingabe(eingabe_pfad)
    system = systemtext(prompt_pfad, beispiele)

    jetzt = datetime.now(timezone.utc)
    ordner = Path(ausgabe_basis) / f"{jetzt.strftime('%Y-%m-%dT%H%M%SZ')}_lauf{lauf_nr}"
    ordner.mkdir(parents=True, exist_ok=False)  # bestehende Ordner werden nie überschrieben

    manifest = {
        "zeit_utc": jetzt.isoformat(),
        "lauf": lauf_nr,
        "echter_aufruf": echt,
        "modell": config["modell"],
        "thinking": config["thinking"],
        "max_tokens": config["max_tokens"],
        "max_woerter": MAX_WOERTER,
        "platzhalter": platzhalter,
        "abgeschlossen": False,  # wird am Ende auf True gesetzt; ein Abbruch bleibt so erkennbar
        "sha256": {
            "prompt": sha256_datei(prompt_pfad), "beispiele": sha256_datei(beispiele_pfad),
            "config": sha256_datei(config_pfad), "wissensbasis": sha256_datei(wissensbasis_pfad),
            "eingabe": sha256_datei(eingabe_pfad), "code_artefakt.py": sha256_datei(__file__),
        },
    }
    schreibe_manifest = lambda: (ordner / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    schreibe_manifest()  # zu Laufbeginn

    anzahl = {"gueltig": 0, "nicht auswertbar": 0, "api_fehler": 0}
    with open(ordner / "ergebnisse.jsonl", "a", encoding="utf-8") as f:
        for z in eingabe:
            roh, fehler, erg = None, None, {}
            eingabe_text, gekuerzt, n_woerter = begrenze_text(z["text"])  # OF-1
            t0 = time.monotonic()  # Laufzeit des Aufrufs (O-2 d), auch bei api_fehler
            try:
                erg = modellaufruf(system, [{"role": "user", "content": eingabe_text}])
                erg = {"text": erg} if isinstance(erg, str) else erg
                roh = erg["text"]
            except Exception as ex:  # kein Wiederholungsversuch; Fehler wird protokolliert
                fehler = f"{type(ex).__name__}: {ex}"
            messung = {"laufzeit_s": round(time.monotonic() - t0, 3), "eingabe_token": erg.get("eingabe_token"),
                       "ausgabe_token": erg.get("ausgabe_token"), "modell_antwort": erg.get("modell_antwort")}
            if fehler:
                zeile = {"kennung": z["kennung"], "status": "api_fehler", "fehler": fehler,
                         "rohausgabe": None, "klasse": None, "ausgabe": None}
            else:
                klasse = pruefe_ausgabe(roh)
                if klasse is None:  # zählt als Fehlklassifikation eigener Kategorie; Rohausgabe bleibt
                    zeile = {"kennung": z["kennung"], "status": "nicht auswertbar", "rohausgabe": roh,
                             "klasse": None, "ausgabe": None}
                else:
                    zeile = {"kennung": z["kennung"], "status": "gueltig", "rohausgabe": roh,
                             "klasse": klasse, "ausgabe": verknuepfe(klasse, wissen)}
            zeile.update(messung)
            zeile.update({"gekuerzt": gekuerzt, "woerter_eingabe": n_woerter})
            zeile["wissensbasis_platzhalter"] = bool(wissen.get("platzhalter"))
            anzahl[zeile["status"]] += 1
            f.write(json.dumps(zeile, ensure_ascii=False) + "\n")
            f.flush()  # sofort, damit ein Abbruch das Bisherige erhaelt

    manifest["abgeschlossen"] = True
    manifest["anzahl"] = anzahl
    schreibe_manifest()
    return ordner


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--eingabe", required=True, help="JSONL mit kennung und text (ausdrücklich, kein Standardpfad)")
    p.add_argument("--lauf", type=int, required=True, help="Laufnummer (1 bis 3 für die Wiederholbarkeit)")
    p.add_argument("--ausgabe-ordner", default=str(HIER / "laeufe"))
    p.add_argument("--prompt", help="Prompt-Datei (Standard: prompt_primaer.md)")
    a = p.parse_args(argv)
    ordner = lauf(a.eingabe, a.lauf, a.ausgabe_ordner, prompt_pfad=a.prompt)
    print(f"Lauf geschrieben nach {ordner}")


if __name__ == "__main__":
    sys.exit(main())
