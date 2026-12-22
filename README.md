# HANutrition 🍎

**Persönliches Ernährungstagebuch für Home Assistant – lokal, mehrbenutzerfähig
und mit separat installierbarem MCP-Agentenadapter.**

Eigenständig ohne HAGym, Pflichtcloud oder eingebautes LLM. Die Daten liegen
lokal in SQLite. Externe Agenten interpretieren Sprache und Bilder; HANutrition
prüft Rechte, speichert Lebensmittel und berechnet Verzehrmengen/Nährwerte selbst.

## Aktuelle Funktionen

- Persönliche Tagebücher mit Frühstück, Mittagessen, Abendessen und Snacks;
  Mengen erfassen, Einträge korrigieren und Tagesübersichten abrufen.
- Kalorien, Protein, Fett und verfügbare Kohlenhydrate; gesamte Kohlenhydrate
  getrennt. Fehlende Werte sind **unbekannt**, nicht null Kalorien.
- Eigene private Lebensmittel mit Marken, Barcodes, Quellen, Varianten und
  unveränderlichen Revisionen. Explizite Freigaben sind von privater Nutzung getrennt.
- Produktportionen sowie persönliche Portionen, Aliase und Favoriten. Ganze/halbe
  Portionen werden serverseitig berechnet, ohne Lebensmittelkopien anzulegen.
- Deklarierte/bekannte, geschätzte und ungeprüfte Legacy-Nährwerte bleiben
  unterscheidbar. Schätzungen benötigen Methode/Herkunft; sie ersetzen keine
  vorhandenen verifizierten Angaben. Menschliche Prüfung ist ein eigener Vorgang,
  keine automatische Aufwertung durch Umbenennen.
- Historische Tagebuch-Snapshots bleiben bei späteren Produktänderungen erhalten.
- Native deutsche HA-Oberfläche mit Foodauswahl, Portionsvorschau und Tagebuch.
- Native HA-Benutzeridentität und zentrale Actor-/Subject-/Scope-Prüfung.
  Ein Administrator erhält nicht automatisch fremde Tagebücher.
- Versionierte WebSocket-API und separat betreibbarer MCP-stdio-Adapter mit
  **13 Werkzeugen** für Suche, Foodanlage, persönliche Portionen, Buchungen,
  Korrekturen und Tagesübersichten. Persistente Idempotenz schützt Wiederholungen.

P1.5.1 einschließlich P1.5.1a/b ist unabhängig technisch abgenommen.
Die praktische OpenClaw-/DEV-Integration und ihre tatsächlich geprüften Grenzen
stehen im [P1.5.2-Bericht](docs/P1_5_2.md).

## Installation in Home Assistant

Vor Updates die HA-Konfiguration und Ernährungsdaten sichern.
[Migrations-/Testhinweise](docs/DEVELOPMENT.md) beachten.

**HACS als benutzerdefiniertes Repository:** HACS → Integrationen →
benutzerdefinierte Repositories → `https://github.com/RTHeinemann/HANutrition`
als **Integration** hinzufügen, herunterladen und HA neu starten.
Dies behauptet keine Aufnahme in den offiziellen HACS-Standardkatalog.

**Manuell:** `custom_components/hanutrition` aus dem gewünschten geprüften Commit
nach `<HA-CONFIG>/custom_components/hanutrition` kopieren und HA neu starten.
Dann **Einstellungen → Geräte & Dienste → Integration hinzufügen → HANutrition**.
Die HANutrition-Seitenleiste öffnen. Das persönliche Onboarding verwendet die
eigene authentifizierte HA-Identität, keine Anzeigenamenzuordnung.

Keine zusätzlichen Python-Pakete in HA installieren: die Integration hat keine
externen Python-Anforderungen. Persönliche Sensoren sind standardmäßig aus;
Aktivierung nur bewusst mit Sichtbarkeitshinweis.

## MCP-Adapter und OpenClaw

Der Adapter wird **außerhalb** von HA in einer eigenen Python-Umgebung installiert
(Python ≥ 3.12):

```bash
python3 -m venv ./hanutrition-agent-venv
./hanutrition-agent-venv/bin/pip install ./agent_adapter
```

In OpenClaw einen separaten Stdio-MCP-Server registrieren. Folgende Werte sind
**Platzhalter**; bestehende Server/Agenteneinstellungen zusammenführen, nicht ersetzen:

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

Token sicher in der Gateway-Prozessumgebung bzw. unterstützten Secret-Verwaltung
bereitstellen, nicht als Literal in Git oder Chat. Zuerst eine isolierte OpenClaw-
Testumgebung, ein separates technisches HA-Konto und synthetische Daten verwenden.
`openclaw mcp doctor hanutrition-dev --probe` prüft Werkzeugerkennung, **nicht**
fachliche Schreibrechte. Die [Agentenanweisung](docs/AGENT_INSTRUCTIONS.md) in den
wirklichen Agentenkontext integrieren: Suchpflicht, Schätzkennzeichnung, Idempotenz
und F34 (offensichtliche Produktartwidersprüche trotz passendem Barcode klären).

### Erforderliche Rechte

- Suche/Fooddetails: `foods:read`; Tagebuch/Tagesübersicht: `diary:read`.
- Foodanlage/persönliche Portionen zusätzlich `foods:write`.
- Buchung/Korrektur zusätzlich `diary:write`.
- Technische Identitäten brauchen explizite, zeitlich gültige Subject-Grants.
  Keine automatische Übernahme der Chatnutzeridentität.
- Adapterseitig `HN_FOOD_WRITES` und `HN_DIARY_WRITES` unabhängig freigeben.
  Die Schalter ersetzen weder serverseitige Scopes noch Grants.
- Der Adapter enthält kein Grantverwaltungs-, Lösch- oder administratives Tool.
  Der Agent darf seine eigenen Rechte nicht vergeben oder destruktive Vorschläge
  selbst bestätigen. Provisionierung bleibt ein vertrauenswürdiger Betreiber-Schritt.

Alle 13 Tools, Fehler- und Wiederaufnahmeverträge: [Adapteranleitung](docs/AGENT_ADAPTER.md).

### Beispielanfragen

- „Suche meinen Proteinquark und zeige mir die Nährwerte.“
- „Buche 150 g davon heute zum Frühstück.“
- „Lege dieses neue Lebensmittel mit den abgelesenen Etikettwerten an.“
- „Ergänze meine persönliche Portion: eine Schale sind 250 g.“
- „Korrigiere die letzte Buchung auf eine halbe Portion.“
- „Zeige mir Kalorien und Makros für heute – auch die fehlenden Angaben.“
- „Buche die Peragia aus diesem Menü zum Mittag. Nährwerte bitte ausdrücklich
  schätzen und die Annahmen nennen.“
- „Heute wieder die Peragia vom letzten Mal, aber nur eine halbe.“

Bildverständnis hängt vom tatsächlich konfigurierten Agentenmodell ab, nicht von
HANutrition. Ein Durchmesser von 24 cm ist kein Gewicht. Ohne belegte Masse
nachfragen oder ausdrücklich unsicher schätzen; niemals g=ml annehmen oder
Daten allein aus dem Durchmesser hochrechnen.

## Datenschutz und Grenzen

- Keine Originalbilder oder vollständigen Dokumente in Provenienz; nur begrenzte
  Quellen-/Methoden-/Unsicherheitstexte.
- Der externe Agent und sein Modell sehen ihre Eingaben und zulässigen Tooldaten.
  Bei Cloudmodellen verlassen diese gegebenenfalls den lokalen Rechner; keine
  versteckte Vision- oder Cloudübermittlung durch HANutrition.
- Rechte und Food-Sichtbarkeit werden auch bei Wiederholungen erneut geprüft.
  Unklare Treffer sind Kandidaten, keine automatische Buchungsfreigabe.
- Ein berechtigter Agent kann trotzdem fachlich falsch auswählen oder eine
  falsche Bezugsbasis angeben. F34/Agentenanweisung und Toolbeschreibungen sind
  keine formale Garantie für Modellgehorsam. Gespeicherte Einträge kontrollieren;
  produktive Schreibfreigabe erst nach eigener Prüfung des tatsächlichen Modells
  und Kontexts. Die praktischen Fehlversuche sind im P1.5.2-Bericht offengelegt.
- HA-/Hostadministratoren und privilegierter Erweiterungscode liegen außerhalb
  der fachlichen Datenschutzgrenze. Lokale Backups enthalten sensible Daten.
- Die minimale UI lädt bis 200 Ergebnisse; die API unterstützt Pagination.
- Keine medizinische Beratung; geschätzte Nährwerte bleiben Schätzungen.

**Noch nicht implementiert/freigegeben:** Open Food Facts/USDA (P1.6), vollständige
Ziel-/Wochenstatistik-/Coachinglogik, vollständiger P1.8-API-Ausbau und automatische
produktive Jarvis-Aktivierung. F26 bleibt dokumentierter UI-Backlog (fehlgeschlagenes
Proposal-Cleanup nach Rechteverlust). Fünf bekannte Legacy-xfails bleiben im alten
Kompatibilitätspfad dokumentiert; keine Ausnahmen für neue normalisierte Fachabläufe.

Alte Legacy-Actions ersetzen nicht die autorisierten UI-/WebSocket-/MCP-Pfade.
Ungebundene Legacy-Daten werden nicht automatisch einer Person zugeordnet oder
fachlich bestätigt.

## Dokumentation und Tests

- [Adapter: Installation, Rechte und Werkzeuge](docs/AGENT_ADAPTER.md)
- [Agentenanweisung](docs/AGENT_INSTRUCTIONS.md) · [DEV-/OpenClaw-Abnahme](docs/P1_5_2.md)
- [Architektur](docs/ARCHITECTURE.md) · [ADRs](docs/adr/README.md)
- [API-Verträge](docs/API_CONTRACT.md) · [Entwicklung/Tests](docs/DEVELOPMENT.md)
- [P1-Roadmap](docs/P1_ROADMAP.md)

```bash
python3 -m pip install -r requirements-test.txt
python3 -m pytest -q
```

Die Unit-Suite ist netzlos; CI ergänzt echte HA-Runtime-, Browser- und MCP-Tests
mit synthetischen Konten. Historische Paketberichte dokumentieren ihren damaligen
Stand, keine aktuellen Freigabeaussagen.

## Lizenz und Autor

MIT für Software. Lebensmittel-/Providerdaten haben gegebenenfalls eigene Lizenz-
und Herkunftsbedingungen. Vorhandenes Branding und Icons bleiben Teil des Projekts.
Autor: Lucas Mueller.
