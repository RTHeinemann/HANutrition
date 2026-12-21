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
Import-/Harnessfehler werden nicht verdeckt. Keine Runtimefixes in P1.1.

- REG-01 Benutzerwechsel aktiviert alle, statt Zielbenutzer auszuwählen.
- REG-02 Handler ignoriert authentifizierten Aufrufer (synthetische Zuordnung).
- REG-03 Eigene Lebensmittel fehlen im Quick-Lookup.
- REG-04 Teilstring ei trifft zuerst reis und bucht ohne Auswahl.
- REG-05 Apfel-Portion 182 g wird als 52 statt 94,64 kcal gespeichert.
- REG-06 Wochenfenster nimmt achten Tag auf (Kalorien und Protein).
- REG-07 Kaloriensensor liefert dict statt Zahl.
- REG-08 Seed speichert Portionsgewicht als Einheit.
- REG-09 Fremdschlüssel nicht aktiviert.

Identitäten: Alice, Bob (Admin ohne fachlichen Fremdzugriff) und Agent mit
alleiniger diary:read-Freigabe auf Alice. Fixtures implementieren keine Rechte;
negative Autorisierungstests folgen mit tatsächlichem Autorisierungskern in P1.2.

## Lesend verifizierte Infrastruktur – 21.12.2026
Host: lucas-pc. `docker ps`, ausgewählte docker-inspect-Felder und
`docker exec hagym-dev-ha python -c ...` (ausschließlich Versionsausgabe).
- HA-Container hagym-dev-ha: homeassistant/home-assistant:2026.12.1.
- Importierte Laufzeitversion: 2026.12.1; Python 3.14.10.
- Host-Port 192.168.178.21:9123 → 8123.
- Config-Mount /home/lucas/projects/HAGym/runtime/ha-config → /config (rw).
- Integrationsmount /home/lucas/projects/HAGym/repo/custom_components/ha_fitness
  → /config/custom_components/ha_fitness (rw); Dashboards read-only.
- hagym-dev-hamcp: ghcr.io/homeassistant-ai/ha-mcp:latest;
  127.0.0.1:19583 → 8086, eigenes Compose-Netz.
- Compose: /home/lucas/projects/HAGym/docker/docker-compose.yml.
- HAGym-Checkout bei Prüfung sauber auf main. Keine Datei dort verändert.
- Keine Secrets gelesen/übernommen, keine HA-API-Schreibaufrufe, keine Neustarts.

Bewertung: HA 2026.12.1 ist primäre Kompatibilitätsbasis. Die gemeinsam genutzte
DEV-Instanz ist kein isolierter HANutrition-Testplatz: beschreibbare HAGym-/Config-
Mounts, vorhandene Daten und Netzwerkzugriff. Deshalb P1.1 keine Installation.
Später separat freigegebene isolierte Testinstanz mit gleicher HA-Version und
synthetischen Konten; keine HAGym-Dateien oder vorhandene DEV-Daten überschreiben.
HA-Mindestversion im bisherigen hacs.json ist nicht neu validiert; P1.1 ändert
weder Manifestversion noch das bisherige Supportversprechen.

## Noch offen
HA-native Tests gegen 2026.12.1, tatsächliche MCP-Actor-/Rückgabedatenweitergabe,
Human-Confirmation-Identitäten, Aufbewahrungsfristen und numerische Grenzwerte.
CI ist vorbereitet; erst der GitHub-Lauf kann dessen Remote-Ergebnis belegen.
