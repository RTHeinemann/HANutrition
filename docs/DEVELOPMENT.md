# Entwicklung und DEV-Eignung

## Aktueller Stand

P1.1–P1.5.1 einschließlich P1.5.1a/b sind technisch abgenommen. Die frühen
Abschnitte unten beschreiben teilweise den damaligen Testaufbau. Gegenwärtig
prüft CI drei Jobs: `unit`, `ha-runtime` und `ha-p15-e2e`, letzterer mit echten
HTTP-/WebSocket-/Browser-/MCP-Pfaden und separatem HA-Prozessneustart.
Der praktische Test mit dem tatsächlich konfigurierten OpenClaw-Modell ist
zusätzlich im [P1.5.2-Bericht](P1_5_2.md) abgegrenzt, nicht durch einen
programmierten MCP-Client ersetzt.

Fünf **unveränderte strict xfails** verbleiben ausschließlich im alten
Kompatibilitätspfad: REG-03, REG-05, REG-06 Kalorien/Protein und REG-08.
REG-01/REG-09 sind regulär behoben. Neue Review-Fälle sind reguläre Tests,
keine zusätzlichen xfails. Die normalisierte Food-/Portions-/Tagebuchlogik
verwendet nicht den defekten alten Quick-Lookup-/Wochenstatistikpfad.

## Offline-Unit-Tests
Python 3.14; Abhängigkeiten ausschließlich Entwicklung:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python -m pytest
```

Nach Installation der Testabhängigkeiten kein Netzwerk/API-Key/HA notwendig.
Keine Runtime-Requirements ergänzt. Netzwerkverbindungen sind in Tests gesperrt.
Datenbank pro Test :memory:, Verzeichnisse ausschließlich pytest tmp_path.
HA-Testdoubles sind fixture-lokal, echte Quelldateien werden importiert; keine
fachlichen Methoden ersetzt. cv-Double ist bewusst KEIN HA-Validator-Test.
Keine Aussage zu HA-Setup, Service-Registrierung oder echter Authentifizierung.

## Bekannte Regressionen
`tests/test_known_regressions.py`: Sollverhalten mit xfail(strict=True,
raises=AssertionError). Unerwarteter Erfolg ist CI-Fehler und erfordert Review;
Import-/Harnessfehler werden nicht verdeckt. Keine Runtimefixes in P1.1. P1.2-Status: [Paketbericht](P1_2.md).

- REG-01 Benutzerwechsel aktiviert alle, statt Zielbenutzer auszuwählen.
- REG-02 in P1.2 durch reguläre Actor-/Subject-/Grant-Tests ersetzt.
- REG-03 Eigene Lebensmittel fehlen im Quick-Lookup.
- REG-04 in P1.2 behoben: exakter Legacy-Schlüssel ei bucht niemals reis.
- REG-05 Apfel-Portion 182 g wird als 52 statt 94,64 kcal gespeichert.
- REG-06 Wochenfenster nimmt achten Tag auf (Kalorien und Protein).
- REG-07 in P1.2 ersetzt: keine globalen Sensoren, optionaler numerischer Subject-Sensor.
- REG-08 Seed speichert Portionsgewicht als Einheit.
- REG-09 Fremdschlüssel nicht aktiviert.

Identitäten: Alice, Bob (Admin ohne fachlichen Fremdzugriff) und Agent mit
alleiniger diary:read-Freigabe auf Alice. Fixtures implementieren keine Rechte;
negative Autorisierungstests folgen mit tatsächlichem Autorisierungskern in P1.2.

## Isolierte Kompatibilitätsbasis
Home Assistant 2026.12.1 / Python 3.14. Automatisierte CI-/Fixture-Skripte
ausschließlich in frischen temporären Umgebungen verwenden, niemals gegen eine
bestehende Instanz. Für P1.5.2 ist zusätzlich eine ausdrücklich freigegebene,
vorher gesicherte DEV-Installation mit eigenen synthetischen Konten zulässig;
die destruktiven Fixture-Skripte bleiben dort verboten. Lokale Infrastruktur-
details und Sicherungen gehören nicht in öffentliche Projektdokumentation.

## Weitere Grenzen
HA-native Tests, MCP-Actor-/Rückgabedatenweitergabe und menschliche Bestätigung
sind inzwischen nachgewiesen; siehe die jeweiligen Paketberichte und finale CI.
Vollständiger API-/Statistikausbau und verbindliche langfristige Aufbewahrungs-
regeln bleiben späteren Paketen vorbehalten. Kein produktives Deployment oder
Providerimport durch die Testskripte.

## P1.3
Transaktionsregression vor/nach Fix, Fehler-/Cancellation-/Reopen-Verhalten und Schema: [P1.3](P1_3.md). REG01 und REG09 sind nun normale Tests.

Native P1.3-Prüfung: `scripts/check_ha_runtime.py` startet nach sauberem HA-Stopp
einen zweiten Python-Prozess im selben synthetischen tmpfs. Damit werden echte
HA-Auth-/Entry-/SQLite-Persistenz, Reload, Neustart und persistente Grants geprüft.
Dieses Skript niemals gegen bestehende Konfiguration ausführen.

P1.3d: Alle sechs Independent-Review-Findings vor Fix reproduziert (8 failed),
keine neuen xfails. Schutz-/Kompatibilitätsdetails und Testmatrix:
[P1.3d](P1_3d.md). Geordnetes Upgrade von bekannter v3 auf v4 mit Backup/Restore.
