# Linux-Bluetooth-/MQTT-Gateway

Der Gatewaydienst läuft ohne Flutter-Oberfläche auf dem Linux-Rechner. Er
verbindet sich per Bluetooth Classic RFCOMM mit dem HC-06, veröffentlicht
Arduino-Sensordaten und bestätigte Relaiszustände bei Mosquitto und leitet
MQTT-Schaltbefehle an den Arduino weiter.

```text
Arduino + HC-06 <-- Bluetooth SPP --> Linux-Gateway -- MQTT --> Mosquitto
                                                             ^
                                                Client-Apps / Dashboard
```

Der Dienst und die Flutter-App dürfen nicht gleichzeitig eine Bluetooth-
Verbindung zum HC-06 halten. Der Gatewaydienst verwaltet Bluetooth; Client-
Apps verwenden MQTT. Derzeit ist der Befehlsempfang im Gateway implementiert.
Die Flutter-App muss noch als reiner MQTT-Client erweitert werden, bevor sie
Pumpenbefehle über MQTT senden kann.

## Topics

| Topic | Richtung | Payload | Retained |
| --- | --- | --- | --- |
| `garten/pumpe/telemetry` | Gateway → Broker | `{"temperature_c":23.0,"humidity_percent":56.0}` | Ja |
| `garten/pumpe/status` | Gateway → Broker | `{"relay_on":true}` | Ja |
| `garten/pumpe/cmd/set` | Client → Gateway | `0` oder `1` | Nein |
| `garten/pumpe/availability` | Gateway → Broker | `online` oder `offline` | Ja |
| `garten/pumpe/gateway/bluetooth` | Gateway → Broker | `online` oder `offline` | Ja |

Der Gatewaydienst verwendet MQTT 5 mit `retainHandling=2`, damit gespeicherte
Schaltbefehle beim Abonnieren nicht erneut zugestellt werden. Er verwirft
zusätzlich retained Nachrichten und Payloads außer exakt `0` oder `1`. Ein
Befehl wird nicht zwischengespeichert, wenn Bluetooth getrennt ist. Die App
sollte den Relaiszustand erst nach `STATE:0` oder `STATE:1` vom Arduino als
bestätigt anzeigen.

## Installation auf Debian/Ubuntu

HC-06 zuerst mit `bluetoothctl` koppeln und sicherstellen, dass der vorhandene
Mosquitto-Dienst lokal auf MQTT/TCP erreichbar ist. Python und die
Abhängigkeiten installieren:

```shell
sudo apt install python3 python3-venv
sudo install -d -o root -g root -m 0755 /opt/garten-gateway
sudo cp gateway/garten_gateway.py /opt/garten-gateway/
sudo python3 -m venv /opt/garten-gateway/venv
sudo /opt/garten-gateway/venv/bin/pip install -r gateway/requirements.txt
sudo useradd --system --no-create-home --shell /usr/sbin/nologin garten-gateway
sudo usermod -aG bluetooth garten-gateway
```

Die Beispielkonfiguration enthält Platzhalter, keine echten Zugangsdaten.
Sie an die geschützte systemweite Konfigurationsdatei kopieren und dort die
tatsächliche HC-06-MAC-Adresse sowie das MQTT-Passwort eintragen:

```shell
sudo install -m 0600 gateway/.env.example /etc/garten-gateway.env
sudoedit /etc/garten-gateway.env
```

Die Vorlage liegt in [`gateway/.env.example`](gateway/.env.example).
Eine lokale Datei namens `gateway/.env` wird von Git ignoriert; die
systemd-Unit verwendet hingegen `/etc/garten-gateway.env`. Beim direkten
Start lädt das Python-Programm automatisch `gateway/.env`. Bereits gesetzte
Prozessvariablen – insbesondere die von systemd eingelesene
`/etc/garten-gateway.env` – haben Vorrang vor den Werten aus der lokalen
`.env`-Datei.

Für einen manuellen Testlauf aus dem Projektverzeichnis:

```shell
cp gateway/.env.example gateway/.env
chmod 600 gateway/.env
nano gateway/.env
gateway/.venv/bin/python gateway/garten_gateway.py
```

Falls die virtuelle Umgebung noch nicht angelegt ist, vorher ausführen:

```shell
python3 -m venv gateway/.venv
gateway/.venv/bin/pip install -r gateway/requirements.txt
```

`MQTT_USERNAME` und `MQTT_PASSWORD` müssen entweder beide gesetzt oder beide
weggelassen werden. Für den Dauerbetrieb Mosquitto mit Authentifizierung und
ACLs konfigurieren; der Gateway-Benutzer braucht Leserechte auf
`garten/pumpe/cmd/set` und Schreibrechte auf die übrigen Gateway-Topics.
Die Konfigurationsdatei sollte nur für root lesbar sein. Echte MAC-Adressen
und Zugangsdaten nicht in `.env.example`, die Unit-Datei oder den Quellcode
schreiben.

Unit installieren und starten:

```shell
sudo install -m 0644 gateway/garten-gateway.service \
  /etc/systemd/system/garten-gateway.service
sudo systemctl daemon-reload
sudo systemctl enable --now garten-gateway
sudo systemctl status garten-gateway --no-pager
sudo journalctl -u garten-gateway -f
```

Der Dienst startet nach einem Fehler automatisch neu. Mit `Ctrl+C` wird nur
die Journal-Anzeige beendet. Dienststatus, Neustart und Logs:

```shell
sudo systemctl restart garten-gateway
sudo systemctl stop garten-gateway
sudo journalctl -u garten-gateway -n 100 --no-pager
```

## Lokale Tests

Die Protokoll- und Befehlsvalidierung kann ohne HC-06 und Broker getestet
werden:

```shell
python3 -m unittest discover -s gateway -p 'test_*.py' -v
```

Die Linux-`socket`-Schnittstelle für RFCOMM, ein gekoppeltes HC-06 und ein
erreichbarer Mosquitto-Broker sind für einen Hardware-End-to-End-Test nötig.
