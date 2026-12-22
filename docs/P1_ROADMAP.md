# P1 Roadmap – freigegeben am 21.12.2026

## Aktueller Freigabestand

P1.1 bis P1.5 sowie P1.5.1 einschließlich P1.5.1a/b sind unabhängig technisch
abgenommen. P1.5.2 umfasst nun ausdrücklich die gesicherte DEV-Installation,
isolierte OpenClaw-/Jarvis-Anbindung, praktische Zwischenabnahme und anschließend
Main-Veröffentlichung nach erfolgreichen Prüfungen. Kein automatisches PROD-
Deployment; dieses nimmt der Betreiber getrennt vor. HAGym bleibt unverändert.
**P1.6 ist noch nicht freigegeben.** F26 bleibt dokumentierter UI-Backlog.

Die folgende ursprüngliche Paketaufteilung bleibt Architektur-/Planungshistorie;
damalige Abnahmesperren abgeschlossener Pakete sind keine aktuellen Blocker.

1. **P1.1 Architektur/Testfundament:** ADRs, Verträge, pytest, CI, reproduzierbare
   Legacy-Regressionen, synthetische Identitäten, MIT. Abnahme: offline ausführbar,
   erwartete Fehler explizit, Runtime unverändert, DEV-Eignung dokumentiert.
2. **P1.2 Lebenszyklus/Autorisierung** (nach 1): Actor/Subject/Operation,
   Fail-closed, kein Admin-Fremdzugriff, private Sensoren Opt-in, Unload/Reload.
   Negative Tests mit zwei Menschen und Agent; Human-/Agentenidentitäten klären.
3. **P1.3 Persistenz/Migration** (nach 2): Schema/Transaktionen, FK, Sicherung und
   Restore. Bestandswerte bewahren, unklare Eigentümer ungebunden. Keine PROD-Migration.
4. **P1.4 Lokaler Katalog** (nach 3): stabile IDs, CRUD/Revisionen, Suchkandidaten,
   private/freigegebene eigene Lebensmittel und gemeinsame öffentliche Importe.
   Null/fehlend sowie available/total getrennt; keine automatische Trefferbuchung.
5. **P1.5 Tagebuch/Snapshots + vertikaler Zwischenabnahmeschnitt** (nach 4):
   CRUD/Revisionen, historische Basis, Idempotenz und Versionskonflikte.
   Vorgezogen: minimale native UI zum Auswählen/Buchen/Ändern, autorisierter
   Agentenpfad capabilities + lokale Suche + eigenes Tagebuch lesen/buchen.
   Destruktive Aktionen nur mit menschlicher Bestätigung. E2E über vorhandene
   OpenClaw-/ha-mcp-Kette mit synthetischen Konten und negativen Zugriffstests.
   Vollständige Agenten-/Statistikfunktionen bleiben späteren Paketen vorbehalten.
6. **P1.6 Provider** (nach 4, separat abnehmbar): OFF/USDA optional, Vertragstests,
   Attribution, Rate-Limits, Offline-Verfügbarkeit importierter Daten. Öffentliche
   Lebensmittel haushaltsweit, keine öffentliche kombinierte Katalogweitergabe.
7. **P1.7 Ziele/Statistik/Qualität** (nach 5): zeitliche Ziele, lokale Intervalle,
   transparente Nenner und fehlende Werte. Available-KH primär. Keine automatische
   Ernährungszieländerung aus Trainingskalorien.
8. **P1.8 Vollständige Agenten-API** (nach 2,5,7): historische/qualitative Abfragen,
   Pagination, Rechteverwaltung, Bestätigung, Fehler-/Versionsverträge; nach 5
   bereits getesteten vertikalen Pfad ausbauen, nicht neu implementieren.
9. **P1.9 Vollständige minimale Bedienoberfläche** (nach 4–8): Providervergleich,
   Ziele, Qualität und alle P1-Abläufe. Nutzt dieselben autorisierten APIs.
10. **P1.10 Gesamtabnahme/Releasevorbereitung:** isolierte HA-Tests, Offline-E2E,
    Mehrbenutzer-/Agentenregression, Migration/Restore, unabhängige Installation
    ohne HAGym, Dokumentation und Paketierung. Kein automatisches Deployment.

## Zwischenabnahme unmittelbar nach P1.5
- Mensch Alice wählt Lebensmittel eindeutig aus und bucht Menge lokal.
- UI zeigt und ändert Eintrag; Snapshot bleibt bei Katalogänderung erhalten.
- Retry nach Neustart erzeugt kein Duplikat.
- Bob/Admin sieht Alices Tagebuch nicht ohne ausdrückliches Recht.
- Lesender Agent darf lesen, aber nicht schreiben; explizit schreibberechtigter
  Agent darf buchen, nicht selbst destruktive Änderungen bestätigen.
- Identitätsloser Aufruf verweigert; MCP nutzt nachweisbar den erwarteten Actor.
- Kein Provider, API-Key, LLM oder HAGym für diese Abläufe nötig.

## Risiken / spätere Entscheidungspunkte
Der frühe Legacy-Prototyp war nicht sicher mehrbenutzerfähig; der aktuelle
normalisierte Pfad verwendet zentrale Autorisierung und explizite Identitäten.
Die verbleibenden Legacy-Grenzen sind kein Ersatz für diesen Pfad.
MIT-Code-Lizenz löst ungeklärte Seed-Herkunft nicht.
Haushaltskatalog darf keine privaten Nutzungsdaten offenlegen. MCP kann unter
technischer Sammelidentität arbeiten: keine erfundene Chatnutzer-Delegation.
HA-Owner/Hostadministrator liegen außerhalb der fachlichen Datenschutzgrenze.
