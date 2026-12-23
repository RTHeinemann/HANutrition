# HANutrition 🍎

[![CI](https://github.com/RTHeinemann/HANutrition/actions/workflows/tests.yml/badge.svg)](https://github.com/RTHeinemann/HANutrition/actions/workflows/tests.yml)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-%3E%3D2024.1-blue)
![License](https://img.shields.io/badge/License-MIT-green)

**Persönliches Ernährungstagebuch für Home Assistant — lokal, mehrbenutzerfähig,
und per WebSocket-API + MCP-Adapter agentenfähig.**

HANutrition arbeitet eigenständig, ohne Cloud und ohne eingebautes LLM. Die
Daten liegen lokal in SQLite. Externe Agenten interpretieren Sprache und
Bilder; HANutrition prüft Rechte, speichert Lebensmittel und berechnet
Verzehrmengen und Nährwerte selbst.

## Funktionen

### Tagebuch

- Mahlzeiten Frühstück, Mittagessen, Abendessen und Snacks; Mengen erfassen,
  Einträge korrigieren, Tagesübersicht abrufen.
- Kompakte Mahlzeiten-Karten (initial eingeklappt) mit Ringdiagrammen: Jede
  Mahlzeit zeigt, wie viel sie am Tagesgesamt von Energie, Protein, Fett und
  verfügbaren Kohlenhydraten beigetragen hat.
- Tagesübersicht mit Donut-Diagramm und Energieanteilen der Makros.
- Löschen nur über menschlich bestätigte Löschvorschläge — Historie bleibt
  erhalten.

### Lebensmittel

- Private Lebensmittel mit Marke, Barcode, Quelle und unveränderlichen
  Revisionen. Archivieren möglich; Hart-Löschen ist durch die Revisionen
  ausgeschlossen (Immutability).
- Produktportionen sowie persönliche Portionen, Aliase und Favoriten.
  Ganze/halbe Portionen werden serverseitig berechnet — keine
  Lebensmittelkopien.
- Bezugsbasis in **Gramm oder Milliliter** (Getränke), Portionen in beiden
  Einheiten.
- Lebensmittel- und Rezept-Bilder per Upload (JPG, PNG oder WebP, max. 2 MB).

### Nährstoffe

- Kernwerte: Energie, Protein, Fett, verfügbare und gesamte Kohlenhydrate.
  Fehlende Werte sind **unbekannt**, nicht null.
- Zusatzwerte: Ballaststoffe, Zucker, gesättigte Fettsäuren, Salz, Natrium,
  **Alkohol** (in g/100 ml gespeichert, Anzeige zusätzlich in % vol) sowie
  Vitamine und Mineralien.
- Deklarierte/bekannte, geschätzte und ungeprüfte Legacy-Werte bleiben
  unterscheidbar. Schätzungen benötigen Methode/Herkunft und ersetzen keine
  verifizierten Angaben. Menschliche Prüfung ist ein eigener Vorgang.

### Rezepte

- Mehrere Lebensmittel/Komponenten zu einem Rezept vereinen, mit Portionen.
- Buchung erzeugt einen Tagebuch-Eintrag pro Komponente — jede mit
  Rezept-Badge und Snapshot des Rezeptnamens.
- Archivieren jederzeit; Hart-Löschen nur, wenn das Rezept noch nie gebucht
  wurde.

### Rechte und Multi-User

- Native HA-Benutzeridentität mit zentraler Actor-/Subject-/Scope-Prüfung.
  Ein Administrator erhält nicht automatisch fremde Tagebücher.
- **Auto-Trust:** Jeder aktive HA-User erhält beim ersten Schreibaufruf
  automatisch seine eigene deterministische Lane (Subject = HA-User-ID) —
  kein Provisionierungs-Ritual, vergleichbar mit HAGym.
- System-Aufrufer (kein Mensch, z. B. ha-mcp) dürfen mit explizitem Subject
  schreiben, wenn die Lane existiert; Lesen und Löschen bleiben
  identitätsgebunden.

### Agenten-Zugang

- Versionierte WebSocket-API (`hanutrition/v1/<operation>`), persistente
  Idempotenz schützt Wiederholungen.
- Separat betreibbarer MCP-stdio-Adapter mit **13 Werkzeugen** für Suche,
  Foodanlage, Portionen, Buchungen, Korrekturen und Tagesübersichten.
- HANutrition selbst hat **keinen Netzwerzzugriff** — externe Datenquellen
  (z. B. BLS/fooddb, Open Food Facts) werden agentenseitig nachgeschlagen und
  dann lokal eingetragen.

### Sensoren

- Optionaler persönlicher Kalorien-Sensor (standardmäßig aus).

## Installation

Vor Updates die HA-Konfiguration und die Ernährungsdaten sichern.

**HACS (benutzerdefiniertes Repository):** HACS → Integrationen →
Benutzerdefinierte Repositories → `https://github.com/RTHeinemann/HANutrition`
als **Integration** hinzufügen, herunterladen, HA neu starten. Keine Aufnahme
in den offiziellen HACS-Standardkatalog behauptet.

**Manuell:** `custom_components/hanutrition` aus einem geprüften Commit nach
`<HA-CONFIG>/custom_components/hanutrition` kopieren und HA neu starten. Dann
**Einstellungen → Geräte & Dienste → Integration hinzufügen → HANutrition**
und die HANutrition-Seitenleiste öffnen. Das Onboarding nutzt die eigene
authentifizierte HA-Identität — keine Anzeigenamen-Zuordnung nötig.

Keine zusätzlichen Python-Pakete in HA installieren: Die Integration hat
keine externen Python-Anforderungen.

## MCP-Adapter und OpenClaw

Der Adapter läuft **außerhalb** von HA in einer eigenen Python-Umgebung
(Python ≥ 3.12):

```bash
python3 -m venv ./hanutrition-agent-venv
./hanutrition-agent-venv/bin/pip install ./agent_adapter
```

In OpenClaw als separaten Stdio-MCP-Server registrieren. Die Werte unten
sind **Platzhalter** — bestehende Einstellungen zusammenführen, nicht
ersetzen:

```json
{
  "mcp": {
    "servers": {
      "hanutrition-dev": {
        "enabled": true,
        "command": "/ABSOLUT/hanutrition-agent-venv/bin/hanutrition-agent",
        "env": {
          "HN_HA_URL": "https://ha-dev.example.invalid",
          "HN_HA_TOKEN": "${HANUTRITION_DEV_TOKEN}",
          "HN_SUBJECTS": "SYNTHETISCHES-SUBJECT",
          "HN_FOOD_WRITES": "false",
          "HN_DIARY_WRITES": "false"
        }
      }
    }
  }
}
```

Token sicher in der Gateway-Umgebung bzw. Secret-Verwaltung bereitstellen,
nie als Literal in Git oder Chat. Zuerst eine isolierte Testumgebung mit
synthetischen Daten verwenden. Die
[Agentenanweisung](docs/AGENT_INSTRUCTIONS.md) in den Agentenkontext
integrieren: Suchpflicht, Schätzkennzeichnung, Idempotenz und F34
(offensichtliche Produktartwidersprüche trotz passendem Barcode klären).

### Erforderliche Rechte

- Suche/Fooddetails: `foods:read`; Tagebuch/Tagesübersicht: `diary:read`.
- Foodanlage/persönliche Portionen zusätzlich `foods:write`.
- Buchung/Korrektur zusätzlich `diary:write`.
- Technische Identitäten brauchen explizite, zeitlich gültige Subject-Grants.
  Keine automatische Übernahme der Chatnutzeridentität.
- Adapterseitig `HN_FOOD_WRITES` und `HN_DIARY_WRITES` unabhängig freigeben.
  Die Schalter ersetzen weder serverseitige Scopes noch Grants.
- Der Adapter enthält kein Grantverwaltungs-, Lösch- oder administratives
  Tool. Destruktive Vorschläge bestätigt nur ein Mensch. Provisionierung
  bleibt ein Betreiber-Schritt.

Alle 13 Tools, Fehler- und Wiederaufnahmeverträge:
[Adapteranleitung](docs/AGENT_ADAPTER.md).

## Datenschutz und Grenzen

- Keine Originalbilder oder vollständigen Dokumente in der Provenienz; nur
  begrenzte Quellen-/Methoden-/Unsicherheitstexte.
- Der externe Agent und sein Modell sehen ihre Eingaben und zulässigen
  Tooldaten. Bei Cloudmodellen verlassen diese gegebenenfalls den lokalen
  Rechner; HANutrition selbst sendet nichts ins Netz.
- Rechte und Food-Sichtbarkeit werden auch bei Wiederholungen erneut
  geprüft. Unklare Treffer sind Kandidaten, keine automatische
  Buchungsfreigabe.
- Ein berechtigter Agent kann trotzdem fachlich falsch auswählen oder eine
  falsche Bezugsbasis angeben. F34/Agentenanweisung sind keine formale
  Garantie für Modellgehorsam. Gespeicherte Einträge kontrollieren;
  produktive Schreibfreigabe erst nach eigener Prüfung des Modells und
  Kontexts.
- HA-/Hostadministratoren und privilegierter Erweiterungscode liegen
  außerhalb der fachlichen Datenschutzgrenze. Lokale Backups enthalten
  sensible Daten.
- Die UI lädt bis 200 Ergebnisse; die API unterstützt Pagination.
- Keine medizinische Beratung; geschätzte Nährwerte bleiben Schätzungen.

## Roadmap / Noch nicht enthalten

- **Ziele-v1-API:** Die Ziele-Infrastruktur existiert bereits
  (`goal_revisions`/`goal_values`, `add_goal`, Scope `goals:write`), aber
  noch keine v1-API dafür.
- **Ernährungsplan:** Geplante Erweiterung (z. B. wiederkehrende Pläne statt
  nur freier Buchungen).
- Wochenstatistik und Coachinglogik.
- F26 bleibt dokumentierter UI-Backlog (fehlgeschlagenes
  Proposal-Cleanup nach Rechteverlust). Fünf bekannte Legacy-xfails bleiben
  im alten Kompatibilitätspfad dokumentiert; keine Ausnahmen für neue
  normalisierte Fachabläufe.

Alte Legacy-Actions ersetzen nicht die autorisierten UI-/WebSocket-/MCP-Pfade.
Ungebundene Legacy-Daten werden nicht automatisch einer Person zugeordnet
oder fachlich bestätigt.

## Dokumentation und Tests

- [Adapter: Installation, Rechte und Werkzeuge](docs/AGENT_ADAPTER.md)
- [Agentenanweisung](docs/AGENT_INSTRUCTIONS.md) ·
  [DEV-/OpenClaw-Abnahme](docs/P1_5_2.md)
- [Architektur](docs/ARCHITECTURE.md) · [ADRs](docs/adr/README.md)
- [API-Verträge](docs/API_CONTRACT.md) · [Entwicklung/Tests](docs/DEVELOPMENT.md)
- [P1-Roadmap](docs/P1_ROADMAP.md)

```bash
python3 -m pip install -r requirements-test.txt
python3 -m pytest -q
```

Die Unit-Suite ist netzlos; CI ergänzt echte HA-Runtime-, Browser- und
MCP-Tests mit synthetischen Konten.

## Lizenz und Autor

MIT für Software. Lebensmittel-/Providerdaten haben gegebenenfalls eigene
Lizenz- und Herkunftsbedingungen. Vorhandenes Branding und Icons bleiben
Teil des Projekts.

Autor: Lucas Mueller.
