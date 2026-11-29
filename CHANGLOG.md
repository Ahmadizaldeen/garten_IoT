# Changelog

## 2026-11-29 – Aktuelle Änderungen auf `feat/linux-gateway-service`

### Hinzugefügt

- Eigenständiger Linux-Gatewayprozess in `gateway/garten_gateway.py`. Er
  verbindet sich direkt per Bluetooth Classic RFCOMM mit dem HC-06, liest und
  validiert Arduino-Zeilen und veröffentlicht DHT11-Werte sowie bestätigte
  Relaiszustände bei Mosquitto.
- MQTT-Befehlsweg vom Broker zum Arduino über `garten/pumpe/cmd/set`. Der
  Gatewayprozess akzeptiert nur die nicht-retained Payloads `0` und `1` und
  verwirft Befehle, wenn Bluetooth getrennt ist.
- MQTT-Availability-Themen für den Gatewayprozess und die HC-06-Verbindung.
- `systemd`-Unit mit automatischem Neustart und Journal-Logging.
- Installations- und Betriebsanleitung für den Linux-Dienst.
- `.env.example` als Vorlage für Bluetooth-Adresse, MQTT-Verbindung und
  Zugangsdaten; echte `.env`-Dateien werden von Git ignoriert.
- Das Gateway lädt beim direkten Start automatisch `gateway/.env`; bereits
  durch systemd oder die Shell gesetzte Umgebungsvariablen haben Vorrang.
- Tests für Zeilenverarbeitung, Eingabevalidierung, MQTT-Nachrichten und
  Befehlsweiterleitung.

### Geändert

- MQTT verwendet für den Gateway-Befehlsempfang MQTT 5 und verhindert, dass
  beim Abonnieren alte gespeicherte Pumpenbefehle erneut zugestellt werden.
- Protokoll-, MQTT- und Hauptdokumentation beschreiben den Linux-Dienst als
  Gateway und Client-Apps als MQTT-Clients.

### Noch nicht enthalten

- Die Flutter-App ist noch nicht zur reinen MQTT-Client-App umgebaut. Sie
  verbindet sich derzeit weiterhin direkt mit Bluetooth und kann den neuen
  MQTT-Befehlstopic noch nicht zur Pumpensteuerung verwenden.
- Hardware-End-to-End-Test mit HC-06 und Mosquitto sowie Installation auf dem
  Ziel-Linux-Rechner stehen noch aus.

## 2026-11-29 – `main` nach dem Stichtag

- Architekturdiagramme für Hardware und Flutter-App wurden ergänzt

## 2026-11-22 – `main`-Baseline

- Flutter-App zur Bluetooth-Steuerung des Arduino-Relais über HC-06; der
  Relaisstatus wird vom Arduino bestätigt.
- DHT11-Temperatur- und Luftfeuchtigkeitswerte werden angezeigt.
- Linux- und Android-Bluetooth-Unterstützung; Linux verwendet RFCOMM.
- MQTT-Veröffentlichung von Telemetrie und bestätigtem Relaisstatus sowie
  MQTT-Matrix im Browser.
- Arduino-Firmware mit Relais, lokalem Taster, DHT11 und Bluetooth-Protokoll.
- Hardware-, Protokoll-, MQTT- und Einrichtungsdokumentation sowie Tests für
  Protokoll, MQTT-Publishing und Flutter-Widgets.
