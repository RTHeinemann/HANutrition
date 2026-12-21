# Entwicklung und DEV-Eignung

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
Home Assistant 2026.12.1 / Python 3.14. Keine vorhandene DEV-Instanz als Testziel verwenden. Ausschließlich synthetische Daten in separater temporärer Umgebung. Lokale Infrastrukturdetails gehören nicht in öffentliche Projektdokumentation.

## Noch offen
HA-native Tests gegen 2026.12.1, tatsächliche MCP-Actor-/Rückgabedatenweitergabe,
Human-Confirmation-Identitäten, Aufbewahrungsfristen und numerische Grenzwerte.
CI ist vorbereitet; erst der GitHub-Lauf kann dessen Remote-Ergebnis belegen.

## P1.3
Transaktionsregression vor/nach Fix, Fehler-/Cancellation-/Reopen-Verhalten und Schema: [P1.3](P1_3.md). REG01 und REG09 sind nun normale Tests.

Native P1.3-Prüfung: `scripts/check_ha_runtime.py` startet nach sauberem HA-Stopp
einen zweiten Python-Prozess im selben synthetischen tmpfs. Damit werden echte
HA-Auth-/Entry-/SQLite-Persistenz, Reload, Neustart und persistente Grants geprüft.
Dieses Skript niemals gegen bestehende Konfiguration ausführen.

P1.3d: Alle sechs Independent-Review-Findings vor Fix reproduziert (8 failed),
keine neuen xfails. Schutz-/Kompatibilitätsdetails und Testmatrix:
[P1.3d](P1_3d.md). Geordnetes Upgrade von bekannter v3 auf v4 mit Backup/Restore.
