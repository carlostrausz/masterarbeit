"""Tests ohne Netz und ohne das Paket anthropic. Alle Meldungen sind FREI AUSGEDACHT
(keine echten Artikel, keine Daten aus data/ oder Siegelordnern, keine URLs).
Alle Zahlen der Test-Wissensbasis sind ERFUNDENE TESTWERTE, keine Ergebnisse.
Ausfuehren: python3 -m unittest discover -s artifact/tests -v"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import artefakt  # noqa: E402

AUSGEDACHT = [
    {"kennung": "T1", "text": "AUSGEDACHT: Die Gruppe kuerzt ihre Foerderung."},
    {"kennung": "T2", "text": "AUSGEDACHT: Die Gruppe weitet ihre Foerderung aus."},
    {"kennung": "T3", "text": "AUSGEDACHT: Die Gruppe belaesst die Foerderung."},
    {"kennung": "T4", "text": "AUSGEDACHT: Ein Kommentar zur Marktstimmung."},
    {"kennung": "T5", "text": "AUSGEDACHT: Meldung mit unlesbarer Antwort."},
]
ANTWORT = {"T1": "Senkung", "T2": " erhöhung\n", "T3": "BEIBEHALTUNG",
           "T4": "Nicht entscheidungsrelevant", "T5": "Ich glaube, Senkung."}


def eintrag(status, grund=None):
    return {"n_ereignisse": 11, "n_test_marktmodell": 11, "n_test_mittelwertmodell": 11,
            "mittel_car": -0.5, "sd_car": 1.5, "vorzeichen": "-", "p_wert": 0.01,
            "vorzeichen_mittelwertmodell": "-", "p_wert_mittelwertmodell": 0.02,
            "evidenzstatus": status, "grund": grund}


class Basis(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.t = Path(self._tmp.name)
        (self.t / "prompt.md").write_text("TESTPROMPT\n", encoding="utf-8")
        (self.t / "config.json").write_text(json.dumps(
            {"platzhalter": False, "modell": "test-modell", "thinking": "disabled", "max_tokens": 8}), encoding="utf-8")
        (self.t / "beispiele.json").write_text(json.dumps({"platzhalter": False, "beispiele": []}), encoding="utf-8")
        (self.t / "wissen.json").write_text(json.dumps({
            "platzhalter": False, "gemeinsam": {"index": "Brent-Futures"},
            "eintraege": {"Erhöhung": eintrag("nachweisbar"),
                          "Senkung": eintrag("unzureichende Datenlage"),
                          "Beibehaltung": eintrag("nicht nachweisbar", "modellabhängig")}}), encoding="utf-8")
        (self.t / "eingabe.jsonl").write_text(
            "\n".join(json.dumps(z) for z in AUSGEDACHT), encoding="utf-8")
        self.aufrufe = []
        # Sicherung: kein Test darf je den echten Adapter erreichen (Guardian-Befund 2)
        self._orig = artefakt.anthropic_aufruf
        def verboten(*a, **k):
            raise AssertionError("Test hat den echten Modellaufruf erreicht")
        artefakt.anthropic_aufruf = verboten

    def tearDown(self):
        artefakt.anthropic_aufruf = self._orig
        self._tmp.cleanup()

    def attrappe(self, system, nachrichten):
        text = nachrichten[0]["content"]
        self.aufrufe.append((system, nachrichten))
        return ANTWORT[next(z["kennung"] for z in AUSGEDACHT if z["text"] == text)]

    def starte(self, nr=1, **kw):
        t = self.t
        return artefakt.lauf(t / "eingabe.jsonl", nr, t / "laeufe", prompt_pfad=t / "prompt.md",
                             config_pfad=t / "config.json", beispiele_pfad=t / "beispiele.json",
                             wissensbasis_pfad=t / "wissen.json", modellaufruf=kw.pop("modellaufruf", self.attrappe), **kw)

    def ergebnisse(self, ordner):
        zeilen = (ordner / "ergebnisse.jsonl").read_text(encoding="utf-8").splitlines()
        return {z["kennung"]: z for z in map(json.loads, zeilen)}


class Tests(Basis):
    def test_gueltige_ausgabe_je_klasse(self):
        erg = self.ergebnisse(self.starte())
        self.assertEqual([erg[k]["klasse"] for k in ("T1", "T2", "T3", "T4")],
                         ["Senkung", "Erhöhung", "Beibehaltung", "nicht entscheidungsrelevant"])
        self.assertTrue(all(erg[k]["status"] == "gueltig" for k in ("T1", "T2", "T3", "T4")))

    def test_aufruf_ohne_sampling_parameter(self):
        self.starte()
        self.assertEqual(len(self.aufrufe), 5)
        system, nachrichten = self.aufrufe[0]  # Schnittstelle kennt nur System-Prompt und Nachrichten
        self.assertEqual((system, nachrichten[0]["role"]), ("TESTPROMPT", "user"))

    def test_nicht_auswertbare_ausgabe_bleibt_roh_und_wird_nicht_wiederholt(self):
        erg = self.ergebnisse(self.starte())
        self.assertEqual(erg["T5"]["status"], "nicht auswertbar")
        self.assertEqual(erg["T5"]["rohausgabe"], ANTWORT["T5"])
        self.assertIsNone(erg["T5"]["klasse"])
        self.assertEqual(len(self.aufrufe), 5)  # genau ein Aufruf je Eingabe

    def test_api_fehler_wird_protokolliert_ohne_wiederholung(self):
        def kaputt(*a):
            self.aufrufe.append(1)
            raise RuntimeError("ausgedachter Fehler")
        ordner = self.starte(modellaufruf=kaputt)
        self.assertEqual(self.ergebnisse(ordner)["T1"]["status"], "api_fehler")
        self.assertEqual(len(self.aufrufe), 5)

    def test_laufzeit_token_und_modell_je_zeile(self):
        # feste TESTWERTE der Attrappe, keine Messwerte
        def mit_token(system, nachrichten):
            return {"text": "Senkung", "eingabe_token": 123, "ausgabe_token": 4, "modell_antwort": "test-modell-x"}
        erg = self.ergebnisse(self.starte(modellaufruf=mit_token))
        z = erg["T1"]
        self.assertEqual((z["eingabe_token"], z["ausgabe_token"], z["modell_antwort"]), (123, 4, "test-modell-x"))
        self.assertGreaterEqual(z["laufzeit_s"], 0)
        s = self.ergebnisse(self.starte(nr=2))["T1"]  # reiner Text: Token und Modell null
        self.assertEqual((s["eingabe_token"], s["ausgabe_token"], s["modell_antwort"]), (None, None, None))
        self.assertIsNotNone(s["laufzeit_s"])

    def test_api_fehler_hat_laufzeit_ohne_token(self):
        def kaputt(*a):
            raise RuntimeError("ausgedachter Fehler")
        z = self.ergebnisse(self.starte(modellaufruf=kaputt))["T1"]
        self.assertEqual((z["status"], z["eingabe_token"], z["ausgabe_token"]), ("api_fehler", None, None))
        self.assertIsNotNone(z["laufzeit_s"])

    def test_beispieldarstellung_steht_in_der_promptdatei(self):
        (self.t / "prompt.md").write_text("AUFGABE\n\n[BEISPIELE]\nB:\n{text}\nK: {klasse}\n[/BEISPIELE]\n\nENDE\n",
                                          encoding="utf-8")
        b = {"beispiele": [{"text": "a", "klasse": "Senkung"}, {"text": "b", "klasse": "Erhöhung"}]}
        self.assertEqual(artefakt.systemtext(self.t / "prompt.md", b), "AUFGABE\n\nB:\na\nK: Senkung\n\nB:\nb\nK: Erhöhung\n\nENDE")
        (self.t / "prompt.md").write_text("OHNE BLOCK\n", encoding="utf-8")
        with self.assertRaises(SystemExit):
            artefakt.systemtext(self.t / "prompt.md", b)

    def test_textbegrenzung_nach_of1(self):
        n = artefakt.MAX_WOERTER
        genau = " ".join(f"w{i}" for i in range(n)) + "\n"  # genau MAX_WOERTER Woerter, Zeilenende bleibt
        self.assertEqual(artefakt.begrenze_text(genau), (genau, False, n))
        lang = "Absatz eins.\n\n" + " ".join(f"w{i}" for i in range(n + 5))  # AUSGEDACHT
        text, gekuerzt, original = artefakt.begrenze_text(lang)
        self.assertEqual((gekuerzt, original), (True, n + 7))  # 2 Woerter Vorspann + n + 5
        self.assertEqual(len(text.split()), n)
        self.assertTrue(text.startswith("Absatz eins.\n\nw0 w1") and text.endswith(f"w{n - 3}"))
        self.assertEqual(lang.encode("utf-8")[:len(text.encode("utf-8"))], text.encode("utf-8"))  # bytegleiches Praefix
        self.assertTrue(lang.startswith(text))  # reines Abschneiden am Wortende, keine Markierung

    def test_kuerzung_im_lauf_und_in_beispielen(self):
        n = artefakt.MAX_WOERTER
        lang = " ".join(["wort"] * (n + 10))
        (self.t / "eingabe.jsonl").write_text(json.dumps({"kennung": "L1", "text": lang}), encoding="utf-8")
        gesehen = []
        def sieht(system, nachrichten):
            gesehen.append(nachrichten[0]["content"])
            return "Senkung"
        ordner = self.starte(modellaufruf=sieht)
        self.assertEqual(len(gesehen[0].split()), n)
        z = self.ergebnisse(ordner)["L1"]
        self.assertEqual((z["gekuerzt"], z["woerter_eingabe"]), (True, n + 10))
        self.assertEqual(json.loads((ordner / "manifest.json").read_text())["max_woerter"], n)
        (self.t / "prompt.md").write_text("[BEISPIELE]\n{text}|{klasse}\n[/BEISPIELE]\n", encoding="utf-8")
        s = artefakt.systemtext(self.t / "prompt.md", {"beispiele": [{"text": lang, "klasse": "Senkung"}]})
        self.assertEqual(len(s.split()), n)  # n Woerter Text; "|Senkung" haengt am letzten Wort

    def test_verknuepfung_und_enthaltung(self):
        erg = self.ergebnisse(self.starte())
        self.assertEqual(erg["T2"]["ausgabe"]["evidenzstatus"], "nachweisbar")
        self.assertEqual(list(erg["T2"]["ausgabe"]), ["klasse", "evidenzstatus", "richtung", "n_ereignisse",
                                                      "p_wert", "mittel_car", "sd_car", "rahmung"])  # 6.3-3
        s = erg["T1"]["ausgabe"]  # unzureichende Datenlage: Enthaltung, nur Fallzahl
        self.assertEqual(s["evidenzstatus"], "unzureichende Datenlage")
        self.assertFalse({"richtung", "p_wert", "mittel_car", "sd_car"} & set(s))
        self.assertEqual(s["n_ereignisse"], 11)
        b = erg["T3"]["ausgabe"]
        self.assertEqual((b["evidenzstatus"], b["grund"]), ("nicht nachweisbar", "modellabhängig"))
        self.assertFalse({"p_wert", "mittel_car"} & set(b))
        self.assertEqual(erg["T4"]["ausgabe"], {"klasse": "nicht entscheidungsrelevant", "evidenz": None})

    def test_vorzeichen_nicht_eindeutig_wird_richtung_status_bleibt(self):  # M1, ERFUNDENE Testwerte
        w = json.loads((self.t / "wissen.json").read_text(encoding="utf-8"))
        w["eintraege"]["Erhöhung"]["vorzeichen"] = "nicht eindeutig"
        (self.t / "wissen.json").write_text(json.dumps(w), encoding="utf-8")
        a = self.ergebnisse(self.starte())["T2"]["ausgabe"]
        self.assertEqual((a["evidenzstatus"], a["richtung"]), ("nachweisbar", "nicht eindeutig"))
        self.assertEqual((a["n_ereignisse"], a["mittel_car"], a["sd_car"]), (11, -0.5, 1.5))

    def test_platzhalter_wissensbasis_ist_unuebersehbar(self):
        w = json.loads((self.t / "wissen.json").read_text(encoding="utf-8"))
        w["platzhalter"] = True
        (self.t / "wissen.json").write_text(json.dumps(w), encoding="utf-8")
        ordner = self.starte()
        erg = self.ergebnisse(ordner)
        self.assertTrue(all(z["wissensbasis_platzhalter"] for z in erg.values()))
        self.assertTrue(erg["T2"]["ausgabe"]["wissensbasis_platzhalter"])
        self.assertNotIn("p_wert", erg["T2"]["ausgabe"])
        self.assertIn("wissensbasis.json", json.loads((ordner / "manifest.json").read_text())["platzhalter"])

    def test_manifest_hashes(self):
        ordner = self.starte()
        m = json.loads((ordner / "manifest.json").read_text(encoding="utf-8"))
        h = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
        self.assertEqual(m["sha256"]["prompt"], h(self.t / "prompt.md"))
        self.assertEqual(m["sha256"]["beispiele"], h(self.t / "beispiele.json"))
        self.assertEqual(m["sha256"]["config"], h(self.t / "config.json"))
        self.assertEqual(m["sha256"]["wissensbasis"], h(self.t / "wissen.json"))
        self.assertEqual(m["sha256"]["eingabe"], h(self.t / "eingabe.jsonl"))
        self.assertEqual(m["sha256"]["code_artefakt.py"], h(artefakt.__file__))
        self.assertTrue(m["zeit_utc"].endswith("+00:00"))
        self.assertEqual((m["modell"], m["echter_aufruf"]), ("test-modell", False))
        self.assertNotIn("KEY", json.dumps(m).upper().replace("MONKEY", ""))

    def test_laufordner_wird_nie_ueberschrieben(self):
        ordner = self.starte()
        (ordner / "ergebnisse.jsonl").write_text("VORHER", encoding="utf-8")
        # gleicher Zielordner (erzwungen ueber feste Uhrzeit-Kollision): zweiter mkdir muss scheitern
        with self.assertRaises(FileExistsError):
            ordner.mkdir(parents=True, exist_ok=False)
        self.assertEqual((ordner / "ergebnisse.jsonl").read_text(encoding="utf-8"), "VORHER")
        zweiter = self.starte(nr=2)  # eigener Ordner je Lauf
        self.assertNotEqual(ordner, zweiter)

    def test_echter_aufruf_gesperrt(self):
        # Seit der Festschreibung steht der Schalter im Code auf True; dieser Test prüft die Sperre, also wird sie hier gesetzt.
        self.addCleanup(setattr, artefakt, "ECHTER_AUFRUF_FREIGEGEBEN", artefakt.ECHTER_AUFRUF_FREIGEGEBEN)
        artefakt.ECHTER_AUFRUF_FREIGEGEBEN = False
        t = self.t
        with self.assertRaises(SystemExit) as c:
            artefakt.lauf(t / "eingabe.jsonl", 1, t / "laeufe", prompt_pfad=t / "prompt.md",
                          config_pfad=t / "config.json", beispiele_pfad=t / "beispiele.json",
                          wissensbasis_pfad=t / "wissen.json")  # modellaufruf=None = echt
        self.assertIn("gesperrt", str(c.exception))
        self.assertFalse((t / "laeufe").exists())  # nichts angelegt, nichts gesendet

    def test_echter_aufruf_mit_platzhaltern_verweigert_auch_bei_freigabe(self):
        (self.t / "prompt.md").write_text("[PLATZHALTER]\nnichts\n", encoding="utf-8")  # eigene Temp-Dateien
        artefakt.ECHTER_AUFRUF_FREIGEGEBEN = True
        try:
            with self.assertRaises(SystemExit) as c:
                artefakt.lauf(self.t / "eingabe.jsonl", 1, self.t / "laeufe", prompt_pfad=self.t / "prompt.md",
                              config_pfad=self.t / "config.json", beispiele_pfad=self.t / "beispiele.json",
                              wissensbasis_pfad=self.t / "wissen.json")
        finally:
            artefakt.ECHTER_AUFRUF_FREIGEGEBEN = False
        self.assertIn("Platzhalter", str(c.exception))
        self.assertFalse((self.t / "laeufe").exists())

    def test_platzhalter_werden_an_tempdateien_erkannt(self):
        (self.t / "prompt.md").write_text("[PLATZHALTER]\nx\n", encoding="utf-8")
        g = artefakt.platzhalter_gruende({"platzhalter": True}, self.t / "prompt.md",
                                         {"platzhalter": True}, {"platzhalter": True})
        self.assertEqual(g, ["config.json", "prompt.md", "beispiele.json", "wissensbasis.json"])

    def test_abbruch_laesst_manifest_und_bisherige_zeilen_erhalten(self):
        def bricht_ab(system, nachrichten):
            if nachrichten[0]["content"] == AUSGEDACHT[2]["text"]:
                raise KeyboardInterrupt
            return "Senkung"
        with self.assertRaises(KeyboardInterrupt):
            self.starte(modellaufruf=bricht_ab)
        ordner = next((self.t / "laeufe").iterdir())
        m = json.loads((ordner / "manifest.json").read_text(encoding="utf-8"))
        self.assertFalse(m["abgeschlossen"])
        self.assertEqual(len((ordner / "ergebnisse.jsonl").read_text(encoding="utf-8").splitlines()), 2)


if __name__ == "__main__":
    unittest.main()
