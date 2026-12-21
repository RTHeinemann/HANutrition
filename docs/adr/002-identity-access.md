# Identität und Zugriff

Status: akzeptiert – Lucas, 21.12.2026.

## Kontext
P1.0 zeigte einen lokalen Prototyp mit unsicheren Benutzer-Fallbacks und uneinheitlicher Datensemantik.

## Entscheidung
HA-Authentifizierung bestimmt den Actor. Angefragter Subject ist kein Berechtigungsnachweis. Serverseitige zentrale Prüfung für jede Operation, auch Legacy-Actions. Eigene Tagebücher und Ziele privat; kein automatischer fachlicher Adminzugriff. Kontextlose Automationen erhalten keinen personenbezogenen Zugriff.

## Konsequenzen und Grenzen
Lese-/Schreibrechte getrennt. Importierte öffentliche Lebensmittel haushaltsweit lesbar/verwendbar; Import- oder Nutzungshistorie bleibt privat. Eigene Lebensmittel privat oder ausdrücklich freigegeben; Freigabe zur Nutzung gewährt keine Bearbeitung. Persönliche Sensoren nur nach explizitem Opt-in mit Sichtbarkeitswarnung. Read-only-HA-Nutzer dürfen nicht schreiben. Keine Geheimhaltung vor Host-/HA-Owner oder privilegiertem Code im gleichen Prozess versprechen.
