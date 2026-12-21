# Schnittstellen und Agenten

Status: akzeptiert – Lucas, 21.12.2026.

## Kontext
P1.0 zeigte einen lokalen Prototyp mit unsicheren Benutzer-Fallbacks und uneinheitlicher Datensemantik.

## Entscheidung
Versionierte strukturierte APIs über WebSocket-Kommandos und geeignete HA-Actions mit Rückgabedaten. Gemeinsame Fachlogik/Autorisierung. Keine LLM-/Frameworkbindung.

## Konsequenzen und Grenzen
Persistente Idempotenz für Buchungsaufträge, optimistische Versionsprüfung, atomare Transaktionen. Getrennte Freigaben pro Subject und Operation. Destruktive Operationen und Zieländerungen benötigen zusätzliche menschliche Bestätigung einer serverseitig gebundenen Vorlage; `confirmed: true` reicht nicht. Eigene Agentenidentität bevorzugt. Native HA-Tokens sind nicht automatisch feingranulare HANutrition-Tokens. OpenClaw/ha-mcp-Pfad früh untersuchen, Identitätsweitergabe darf nicht unterstellt werden.
