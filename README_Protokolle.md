# Kommunikationsprotokolle

Dieses Dokument beschreibt die Kommunikation zwischen Arduino, HC-06,
Linux-Gateway, MQTT-Broker, Client-Apps und Browser-Dashboard.

## Datenweg

```text
DHT11 ──> Arduino ──Bluetooth SPP──> Linux-Gateway ──MQTT/TCP──> Mosquitto
Relais <── Arduino <──Bluetooth SPP── Linux-Gateway                │
Client-App ───────────────────────────MQTT/TCP─────────────────────┤
Browser-Dashboard ───────────────MQTT über WebSockets──────────────┘
```

Im Dauerbetrieb spricht der Arduino über RFCOMM mit dem Linux-Gatewaydienst.
Der Dienst übersetzt Sensormeldungen und bestätigte Relaiszustände nach MQTT
und leitet erlaubte MQTT-Schaltbefehle an den Arduino weiter. Client-Apps und
das Browser-Dashboard verwenden MQTT und verbinden sich nicht selbst mit dem
HC-06. Die Linux-Flutter-App und der Gatewaydienst dürfen nicht gleichzeitig
das HC-06 verwenden. Einrichtung des Dienstes: [README_Gateway.md](README_Gateway.md).

## Bluetooth SPP

Die serielle Verbindung läuft mit **9600 Baud**. Das Gateway sendet einzelne
ASCII-Zeichen. Für Befehle ist kein Zeilenende erforderlich. Antworten des
Arduino sind zeilenbasiert und enden mit einem Zeilenumbruch.

### Befehle über Bluetooth vom Gateway an den Arduino

| ASCII | Bedeutung |
| --- | --- |
| `1` | Relais einschalten |
| `0` | Relais ausschalten |
| `?` | Aktuellen Relaiszustand abfragen |

Der lokale Taster am Arduino schaltet das Relais unabhängig von der App um. Auch in diesem Fall sendet der Arduino eine Statusmeldung.

### Meldungen vom Arduino an das Gateway

| Beispiel | Bedeutung |
| --- | --- |
| `STATE:1` | Arduino meldet das Relais als eingeschaltet |
| `STATE:0` | Arduino meldet das Relais als ausgeschaltet |
| `DHT:23.0,56.0` | Temperatur in °C, danach relative Luftfeuchtigkeit in % |
| `DHT:ERR` | DHT11-Messung fehlgeschlagen oder Messwert außerhalb des gültigen Bereichs |

Die DHT11-Messung wird alle zwei Sekunden ausgeführt. Temperatur und Luftfeuchtigkeit werden mit einer Nachkommastelle übertragen. `STATE:1` und `STATE:0` beschreiben den vom Arduino gesetzten Relaiszustand; es gibt keine unabhängige elektrische Rückmeldung von der Pumpe.

Beim Start setzt die Firmware das Relais auf AUS und meldet den Zustand. Beim
Verbindungsaufbau fragt das Gateway mit `?` erneut nach. Der Status wird erst
nach einer `STATE:`-Rückmeldung als bestätigt veröffentlicht.

### Zeilenverarbeitung

Bluetooth-Daten können in mehreren Paketen eintreffen. Das Gateway puffert deshalb empfangene Bytes, bis ein Zeilenumbruch vorliegt,
und wertet erst dann eine vollständige Meldung aus. Ein einzelnes `\r` oder
`\n` wird beim Parsen entfernt. Der Empfangspuffer wird verworfen, wenn er
ohne vollständigen Zeilenumbruch mehr als 128 Zeichen erreicht.

Das Gateway akzeptiert DHT11-Werte nur in plausiblen Grenzen:

- Temperatur: 0 bis 50 °C
- Luftfeuchtigkeit: 0 bis 100 %

Unvollständige, falsch formatierte oder ungültige Zeilen werden nicht als Messwerte angezeigt.

## MQTT

Der Linux-Gatewaydienst veröffentlicht die über Bluetooth empfangenen Daten
und den vom Arduino bestätigten Relaiszustand bei Mosquitto. Standardport für
MQTT/TCP ist **1883**.

### Topics und Payloads

| Topic | QoS | Retained | Payload-Beispiel | Inhalt |
| --- | ---: | --- | --- | --- |
| `garten/pumpe/telemetry` | 0 | Ja | `{"temperature_c":23.0,"humidity_percent":56.0}` | DHT11-Messwerte |
| `garten/pumpe/status` | 1 | Ja | `{"relay_on":true}` | Vom Arduino bestätigter Relaiszustand |
| `garten/pumpe/cmd/set` | 1 | Nein | `1` oder `0` | Client-Befehl zum Schalten des Relais |
| `garten/pumpe/availability` | 1 | Ja | `online` oder `offline` | Gatewayprozess erreichbar |
| `garten/pumpe/gateway/bluetooth` | 1 | Ja | `online` oder `offline` | Bluetooth-Verbindung zum HC-06 |

Ein retained-Wert bleibt beim Broker gespeichert. Ein neu verbundener Client
erhält dadurch den zuletzt veröffentlichten Wert, auch wenn gerade keine neue
Messung eintrifft. Dieser Wert kann veraltet sein und belegt weder eine
aktuelle Bluetooth-Verbindung noch den tatsächlichen Betrieb der Pumpe.
Pumpenbefehle werden nicht retained gesendet; der Gatewaydienst verwirft
retained Befehle und leitet nur die exakten Payloads `0` und `1` weiter.

Der Gatewaydienst veröffentlicht Statusänderungen erst nach einer
bestätigenden Arduino-Meldung. Client-Apps und Dashboards lesen den
bestätigten Status und senden Schaltbefehle an `garten/pumpe/cmd/set`.
Die Flutter-App muss noch auf diese MQTT-Client-Rolle umgestellt werden.

### MQTT im Browser

Browser können keine normale MQTT/TCP-Verbindung zu Port 1883 öffnen. Das HTML-Dashboard verwendet MQTT.js über WebSockets. Mosquitto muss dazu zusätzlich einen WebSocket-Listener anbieten (in dieser Installation standardmäßig Port **9001**). Das Dashboard abonniert standardmäßig `garten/pumpe/#`, damit es beide Topics erhält.

Das Dashboard erwartet für Sensorwerte die JSON-Schlüssel `temperature_c` und `humidity_percent`, für den Status `relay_on`. Ein bestätigter Wechsel des Relaiszustands wird zusätzlich als farbiger `1`- oder `0`-Marker in der Pumpenrelais-Spalte dargestellt.

## Sicherheit und Verbindung

- Der Linux-Gatewaydienst verwendet lokal `127.0.0.1`; mobile Clients benötigen die im VPN oder lokalen Netzwerk erreichbare Broker-Adresse.
- Broker-Zugangsdaten nicht in Quellcode, Screenshots oder öffentliche Dokumentation eintragen.
- `ws://` und MQTT auf Port 1883 übertragen Daten unverschlüsselt. Nur in einem vertrauenswürdigen, lokalen Netzwerk verwenden.
- WebSocket- und MQTT-Ports nicht ungeschützt ins Internet freigeben. Authentifizierung und gegebenenfalls Broker-ACLs müssen Lesen und Schreiben auf die benötigten Topics begrenzen.
- Für Zugriff über unsichere Netzwerke ist eine verschlüsselte Verbindung erforderlich. Die Matrix kann `wss://` mit einem entsprechend konfigurierten Broker verwenden; TLS für MQTT/TCP ist in der aktuellen App nicht konfigurierbar.

## Fehlersuche

| Symptom | Prüfen |
| --- | --- |
| App meldet Sensorfehler | DHT11-Versorgung, Masse, Datenleitung an D8 und gegebenenfalls Pull-up-Widerstand prüfen. |
| Relaisstatus bleibt unbekannt | Firmware mit `STATE:`-Antworten verwenden; Bluetooth-Verbindung und `?`-Abfrage prüfen. |
| App zeigt Messwerte, MQTT-Client erhält nichts | Broker-Host, Port, Authentifizierung, Netzwerk und Schreibrechte der App prüfen. |
| Dashboard verbindet sich nicht | WebSocket-Listener, URL (`ws://<Laptop-IP>:9001`), Browser-Zugangsdaten und Leserechte prüfen. |
| Dashboard zeigt Sensorwerte, aber keinen Pumpenstatus | Topic `garten/pumpe/#` abonnieren und prüfen, ob `garten/pumpe/status` veröffentlicht wird. |
