# Cohvera Q-box Connector

Lichte Python-connector die Plenion-data vanaf het bedrijfsnetwerk via HTTPS naar Cohvera stuurt. De bestaande JSON-exportconnector gebruikt Python 3.10+ zonder pip-pakketten of Docker. De rechtstreekse HFSQL-serverreader gebruikt Docker met de officiële driver en x86-64-emulatie op ARM64.

## Wat staat waar?

| Bestand | Functie |
| --- | --- |
| `plenion/server/` | Rechtstreekse HFSQL-serverreader, configuratie en diagnose |
| `plenion/` | Offline verwerking van een bevestigde Plenion-backup |
| `scripts/build_reader.py` | Bouwt het standalone readerarchief zonder configuratie of data |
| `qbox_sync.py` | Bron lezen, controleren en synchroniseren |
| `test_qbox.py` | Tests zonder productieverbinding |
| `qbox.env.example` | Voorbeeldinstellingen, zonder sleutel |
| `cohvera-qbox.service` | Automatisch draaien via systemd |
| `docs/INSTALLATIE.md` | Installatie en updates per machine |

De ontvangende API, bedrijfsrechten en tv-weergave blijven in [Cohvera/Portal](https://github.com/Cohvera/Portal). Deze repository is voortaan de enige onderhoudsplek voor de connectorcode.

## Status

Er is een eerste installeerbare **LoxBerry-plugin (0.1.0)** met configuratiescherm, verbindingscontrole, handmatig synchroniseren, automatische synchronisatie en statusoverzicht. De plugin neemt een bestaande standalone-configuratie over en bewaart instellingen bij een pluginupdate. De code is lokaal getest; installatie op echte LoxBerry-hardware moet nog als pilot worden gecontroleerd.

Portal ondersteunt een unieke importsleutel per bedrijf (`QBOX_IMPORT_KEY_QHOME`, `QBOX_IMPORT_KEY_TOMME` en `QBOX_IMPORT_KEY_WARCO`). De Qbox gebruikt de sleutel van haar doelbedrijf. Voor oudere installaties is `QBOX_IMPORT_API_KEY` met `QBOX_IMPORT_COMPANY` op de Portal-server nog beschikbaar.

Bestaande Q-box-installaties blijven werken. Het verplaatsen van de broncode wijzigt geen draaiende service of productieconfiguratie.

## Testen

Vanuit deze repository:

```sh
python3 -m unittest discover -s . -p 'test_*.py'
python3 -m compileall -q qbox_sync.py plugin/bin scripts
python3 -m unittest discover -s plenion -p 'test_*.py'
python3 -m unittest discover -s plenion/server -p 'test_*.py'
python3 scripts/build_plugin.py
python3 scripts/build_reader.py
```

## Welke handleiding heb ik nodig?

| Route | Handleiding | Gebruik |
| --- | --- | --- |
| Warco: HFSQL-replica → Docker-reader → Portal | [Rechtstreekse HFSQL-reader](plenion/server/README.md) | Projecten, projectstatussen, extra velden, voertuigen, sync-aanvragen en verbindingsdiagnose. |
| Tomme: Central Data Hub → Python-connector → Portal | [DataHub-connector](docs/INSTALLATIE.md) | Projecten, afzonderlijke upload van voertuigen en optionele NAS-metingen. |
| Offline HFSQL-bestandskopie → reader → Portal | [Offline-backupverwerking](plenion/README.md) | Afzonderlijke implementatie, met eigen bronconfiguratie en controles. |
| Bestaande LoxBerry-plugin | [Pluginhandleiding](docs/LOXBERRY.md) | Installatie en beheer van de JSON-connector. |

Controleer de draaiende installatie voordat je instellingen wijzigt:

```sh
systemctl list-unit-files 'cohvera*' --no-pager
systemctl show cohvera-reader-sync.service -p LoadState -p WorkingDirectory
systemctl show cohvera-qbox.service -p LoadState -p ActiveState -p EnvironmentFiles
```

In december 2026 waren Warco en Tomme aangesloten via respectievelijk de directe HFSQL-reader en de DataHub-connector. Bevestig de actieve installatie en het actuele netwerkadres op de machine zelf.

## Rechtstreekse Plenion-reader

De nieuwste zelfstandige reader staat in [`plenion/server`](plenion/server/README.md). Bouw met `python3 scripts/build_reader.py`; het pakket komt in `dist/cohvera-plenion-reader.tar.gz`. Voor een bestaande Qbox gebruik je de installatiemap uit `WorkingDirectory`, bij Warco eerder `/opt/loxberry/plenion-reader`. Stel bij een nieuwe installatie upload-config in, test sync en activeer auto-install; zie de readerhandleiding. De reader verstuurt projecten en optioneel voertuigen via HTTPS en controleert aanvragen vanuit Portal. Hij is nog niet in de bestaande LoxBerry-plugin geïntegreerd.

De offline-backuproute staat apart beschreven in [`plenion/README.md`](plenion/README.md). De API-wijzigingen die daarvoor nodig zijn, blijven in Portal.

## Installatie en updates

Voor de plugin: volg [LoxBerry installeren en configureren](docs/LOXBERRY.md). Upload het gebouwde `dist/cohvera-qbox-0.1.0.zip` in het pluginbeheer van LoxBerry. Bronbestanden staan in `plugin/`; het pakket neemt `qbox_sync.py` automatisch mee.

Voor de bestaande standalone-installatie: volg [de scripthandleiding](docs/INSTALLATIE.md). Daar staat het script op `/opt/cohvera-qbox/qbox_sync.py`, met instellingen in `/etc/cohvera-qbox/qbox.env`.

Commit nooit echte `.env`-bestanden, API-sleutels, certificaatsleutels, runtime-status of productie-exportbestanden. Kopieer bij een update de bestaande apparaatconfiguratie niet terug naar deze repository.
