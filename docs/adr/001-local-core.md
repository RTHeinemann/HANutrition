# Lokaler Integrationskern

Status: akzeptiert – Lucas, 21.12.2026.

## Kontext
P1.0 zeigte einen lokalen Prototyp mit unsicheren Benutzer-Fallbacks und uneinheitlicher Datensemantik.

## Entscheidung
Native, eigenständig installierbare HA-Integration. Domain `hanutrition` und SQLite-Pfad `/config/hanutrition/hanutrition.db` bleiben erhalten. Keine obligatorische Cloud/LLM-Abhängigkeit, keine technische Pflichtabhängigkeit von HAGym. HAFS bleibt funktionale Inspiration ohne Codeübernahme.

## Konsequenzen und Grenzen
Modularer Monolith: dünne HA-Adapter → Autorisierung → Anwendungsdienste → Repositories. Executor-I/O, keine DB-Zugriffe in Entity-Properties. HA-eigene HTTP-Clients für optionale Provider. Keine zweite Serveranwendung, kein ORM ohne belegten Bedarf. HAGym-Kompatibilität über Benutzer-ID, Zeit-/Einheiten- und API-Konventionen, nicht interne Imports.
