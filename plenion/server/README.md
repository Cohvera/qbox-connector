# Projecten rechtstreeks uit een Plenion/HFSQL-server lezen

Dit is een kleine zelfstandige lezer voor de Q-box. Hij haalt projectrecords uit de tabel `PROJ` en schrijft `data/projects.json`. Er is geen kopie van de database, PureSync of Central Datahub nodig voor deze verbinding.

```
Plenion/HFSQL-server:4900 → Q-box: reader → data/projects.json
```

De server die je invult bepaalt welke gegevens je krijgt. Voor Warco is de ingestelde database `data_Warco` op de HFSQL-replica. De productie-HFSQL is eerder geïdentificeerd als `192.168.16.7`; het replica-adres `192.168.16.39` is historisch en is later gewijzigd. Controleer het actuele adres in de lokale readerconfiguratie. De Tomme-installatie gebruikt volgens de controle van 14 december 2026 de [DataHub-connector](../../docs/INSTALLATIE.md). Eerder onderzochte directe Tomme-adressen waren `192.168.10.90:4900` en de Synology-reader op `192.168.10.228:4900`. De uploadfrequentie bepaalt hoe vaak Portal de gekozen bron leest; de actualiteit van de replicatie of backup bepaalt de inhoud van die bron.

## Bestanden, services en controles

| Bestand, relatief aan de readermap | Functie |
| --- | --- |
| `data/connection.json` | HFSQL-host, poort, database, gebruiker, wachtwoord en tekstcodering. |
| `data/upload.json` | HTTPS-adres van Portal, bedrijfssleutel en optioneel ZeroTier-adres van de Portal-server. |
| `data/vehicle-options.json` | Optionele selectie van voertuigen uit RESOURCE. |
| `data/reader-options.json` | Laatst ontvangen en gevalideerde project- en kolomselectie uit Portal. |
| `data/applied-reader-options.json` | Revisie van de laatst geslaagde import. |
| `data/hfsql-schema.json` en `data/project-statuses.json` | Gemelde PROJ-kolommen en PRS-statussen; statuslijst wordt bij iedere sync opgehaald. |
| `data/portal-projects.json` | Laatste volledige lokale portaalexport. |
| `data/last-sync.json` en `data/last-sync-failure.json` | Lokale diagnose van de laatste poging en laatste fout. |

`cohvera-reader-sync.timer` plant de projectimport per kwartier. `cohvera-reader-command.timer` controleert iedere 30 seconden of Portal een sync heeft aangevraagd. `cohvera-hfsql-version-check.timer` is een afzonderlijke, optionele dagelijkse versiecontrole. Controleer de werkelijke installatiemap met:

```sh
systemctl show cohvera-reader-sync.service -p LoadState -p WorkingDirectory
systemctl list-timers 'cohvera-reader*' --all --no-pager
```

In de zo gevonden readermap kun je het actuele HFSQL-doel controleren zonder het wachtwoord of de importsleutel af te drukken:

```sh
sudo python3 -c 'import json; c=json.load(open("data/connection.json")); print({k:c.get(k) for k in ("host","port","database","user","encoding")})'
```

## 1. Op je Mac: overzetten

Bouw het pakket vanuit de qbox-connector-repository met `python3 scripts/build_reader.py`. Voer daarna uit in Terminal op je Mac (vervang het Q-box-adres als je een ander toestel gebruikt):

```sh
scp /Users/milansaelens/Development/cohvera/qbox-connector/dist/cohvera-plenion-reader.tar.gz loxberry@10.121.15.44:~/
ssh loxberry@10.121.15.44
```

## 2. Op de Q-box: installeren

Je terminal moet nu `loxberry@loxberry` tonen. Pak het pakket uit:

```sh
mkdir -p ~/plenion-reader
tar -xzf ~/cohvera-plenion-reader.tar.gz -C ~/plenion-reader
cd ~/plenion-reader
```

Eenmalig op Debian 12/LoxBerry, als Docker/emulatie nog ontbreekt:

```sh
sudo apt-get update
sudo apt-get install -y docker.io qemu-user-static binfmt-support
sudo systemctl enable --now docker
sudo update-binfmts --enable qemu-x86_64
```

Daarna:

```sh
sudo ./plenion.sh install
./plenion.sh configure
sudo ./plenion.sh test
```

`install` haalt de officiële PC SOFT-driver automatisch op, controleert de SHA-256 en test of de driver initialiseert. De eerste installatie kan op een kleine Q-box meerdere minuten duren. Er wordt geen poort geopend en geen permanent proces gestart.

Bij `configure` vul je in:

- **Serveradres:** verplicht invullen bij een nieuwe configuratie; gebruik de Plenion/HFSQL-server van dit bedrijf. Een bestaand ingesteld adres blijft behouden. Pas dit aan als jouw Plenion-server een ander adres heeft.
- **Poort:** normaal `4900`.
- **Databasenaam:** de exacte database op deze HFSQL-server. Nog onbekend? Laat leeg om eerst een metadata-overzicht te proberen. Geen pad naar een map of `.fic`-bestand.
- **Gebruiker/wachtwoord:** een bestaande HFSQL-databaselogin met leesrecht op `PROJ`. Dit is niet je LoxBerry-, Microsoft- of Synology-login. Het script kan deze gegevens niet afleiden of aanmaken.

Bij hetzelfde serveradres, poort en account behoudt Enter het al opgeslagen wachtwoord. Bij een ander account of serveradres moet je het opnieuw invullen. `/leeg` stelt alleen op jouw expliciete keuze een leeg wachtwoord in. Er worden geen standaardwachtwoorden geprobeerd.

Het wachtwoord wordt onzichtbaar ingevoerd en lokaal met bestandsrechten 600 bewaard. Voer `configure` zonder sudo uit. De container leest de configuratie via een alleen-lezenmount; het wachtwoord staat niet in de Docker-commandoregel of image.

## Databasenaam nog onbekend?

Na `configure` met je bestaande HFSQL-account:

```sh
sudo ./plenion.sh databases
```

Dit probeert één aangemelde verbinding met de standaard ODBC-catalogusfunctie. Het probeert geen databasenamen of andere accounts. **Ondersteuning door de HFSQL-driver/server is nog niet op jouw server bevestigd.** Sommige drivers vereisen al een databasenaam om aan te melden of bieden geen catalogusoverzicht. Een fout of lege lijst bewijst daarom niet dat je account ongeldig is of dat er geen databases bestaan.

Kies een ontvangen naam, of een naam die je van je beheerder hebt:

```sh
./plenion.sh database
sudo ./plenion.sh tables
sudo ./plenion.sh test
```

`database` wijzigt uitsluitend de databasenaam en behoudt je account. `tables` vraagt alleen tabelnamen op; het wijzigt geen gegevens. De naam `tomme_energie_analysis_v2` uit de andere repository hoort bij de replica en wordt niet automatisch ingevuld voor `.90`.

De metadata-aanroep volgt [SQLTables uit de ODBC-specificatie](https://learn.microsoft.com/en-us/sql/odbc/reference/syntax/sqltables-function); dit is geen bevestiging van ondersteuning door de HFSQL-server.

### HFSQL-serverversie vergelijken

#### WARCO via Windows en Docker

Lees de HFSQL-build op productie `192.168.16.7` lokaal uit met PowerShell.
Gebruik een beheerconsole als je account de versiegegevens van het proces
op poort 4900 niet kan lezen:

```powershell
powershell.exe -NoProfile -NonInteractive -File .\probe_hfsql_windows.ps1
```

Op de Docker-host (eerder `192.168.16.39`; controleer het actuele adres) lees je het geïnstalleerde pakket uit de
actieve HFSQL-container. Zet `probe_hfsql_docker.py` en
`maintain_hfsql_replica.py` in dezelfde map. Neem de container die `data_Warco`
op poort 4900 serveert:

```sh
python3 probe_hfsql_docker.py --container CONTAINERNAAM
```

Vergelijk de Windows-`serverVersion` met **General** in HFSQL Control Center
op productie. Noteer op de replica het volledige enginebuildnummer uit
**General** bij de gemelde Docker-`packageVersion`. Bewaar die combinatie in
een JSON-object, bijvoorbeeld `{"31.0.059":"31.0.123.4"}` als illustratie.
Met `--build-map /pad/naar/builds.json` geeft de Docker-probe ook
`serverVersion` door. Bevestig deze koppeling voor elke nieuwe pakketversie.

Als SSH naar beide hosts al werkt, kun je de bestaande checker op een Linux-host
met deze probes configureren. Pas gebruikers, paden en containernaam aan.
De PowerShell- en Python-scripts moeten op de bijbehorende hosts staan:

```json
{
  "productionProbe": ["ssh", "-o", "BatchMode=yes", "beheer@192.168.16.7", "powershell.exe", "-NoProfile", "-NonInteractive", "-File", "C:/HFSQL-tools/probe_hfsql_windows.ps1"],
  "replicaProbe": ["ssh", "-o", "BatchMode=yes", "beheer@192.168.16.39", "python3", "/opt/hfsql-tools/probe_hfsql_docker.py", "--container", "CONTAINERNAAM", "--build-map", "/opt/hfsql-tools/builds.json"]
}
```

#### Dagelijkse controle op de Qbox

Bewaar de WARCO-configuratie als
`/opt/loxberry/plenion-reader/data/hfsql-maintenance.json`. Gebruik een bestand
met rechten `600`, leesbaar voor `loxberry`. De controle gebruikt de SSH-toegang
van dat account en moet zonder interactieve aanmelding beide hosts kunnen bereiken.
Gebruik hiervoor de volledige qbox-connector-checkout op de Qbox of kopieer de genoemde scripts afzonderlijk. Het zelfstandige readerarchief bevat de onderhoudsscripts en systemd-units niet. Voer vanuit de checkout eerst één controle uit:

```sh
sudo install -m 0755 scripts/maintain_hfsql_replica.py /opt/loxberry/plenion-reader/maintain_hfsql_replica.py
cd /opt/loxberry/plenion-reader
sudo -u loxberry python3 maintain_hfsql_replica.py --config data/hfsql-maintenance.json
```

Zodra beide buildnummers kloppen, voer vanuit dezelfde checkout op de Qbox uit:

```sh
sudo install -m 0644 scripts/systemd/cohvera-hfsql-version-check.service \
  scripts/systemd/cohvera-hfsql-version-check.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now cohvera-hfsql-version-check.timer
systemctl list-timers cohvera-hfsql-version-check.timer
```

De timer draait dagelijks om 06:00 Belgische tijd en haalt een gemiste
controle in nadat de Qbox opnieuw online komt. Een verschil verschijnt in
het log. De timer voert alleen de versiecontrole uit. Bekijk het resultaat via
`sudo journalctl -u cohvera-hfsql-version-check.service -n 30 --no-pager`.

#### ODBC-diagnose en native uitlezing

Na een readerupdate geeft `sudo ./plenion.sh version` de ODBC-waarden
`odbcDbmsVersion` en `driverVersion` terug. Oudere readers noemen de eerste
waarde `serverVersion`. De WARCO-replica gaf `20.00.0000` als ODBC-DBMS-versie;
die waarde bevestigt geen exact HFSQL-enginebuildnummer. Geef voor productie
een apart, afgeschermd verbindingsbestand met dezelfde JSON-velden door:

```sh
sudo ./plenion.sh version /etc/cohvera-plenion/production-connection.json
```

Gebruik een bestaand leesaccount. Deze opdracht opent een HFSQL-verbinding voor
ODBC-metadata en leest geen tabellen. De werkelijke engineversie staat onder
**General** van elke server in HFSQL Control Center. Voor automatisering
vraagt `scripts/hfsql_engine_version.wl` de engineversie op via
`HInfoServer(..., hInfoVI)`. Gebruik dit bronbestand als initialisatiecode van
een WINDEV-project zonder analyse of startvenster. Bouw een uitvoerbaar bestand
voor de machine waarop de controle draait en installeer het met de bijhorende
WINDEV-runtime. Die machine moet beide HFSQL-servers kunnen bereiken. De
qbox-connector-checkout bevat de broncode en de Python-wrapper. Het native
uitvoerbare bestand moet nog met WINDEV worden gebouwd.

Vanuit de checkout kan `scripts/maintain_hfsql_replica.py --config <bestand>` de
twee native probes vergelijken. De laatste uitvoerregel van een probe moet
JSON zijn met `serverVersion` (bijvoorbeeld `28.0.123.4`). De checker weigert
ODBC-versierapporten. Gebruik `scripts/probe_hfsql_engine.py` om het resultaat van
het native programma door te geven. Stel in de aparte verbindingsbestanden
`192.168.16.7` in voor productie en `192.168.16.39` voor de replica:

```json
{
  "productionProbe": ["python3", "/pad/naar/probe_hfsql_engine.py", "/pad/naar/hfsql_engine_version", "/etc/cohvera-plenion/production-connection.json"],
  "replicaProbe": ["python3", "/pad/naar/probe_hfsql_engine.py", "/pad/naar/hfsql_engine_version", "/opt/loxberry/plenion-reader/data/connection.json"]
}
```

Exitcode `0` betekent gelijke versies, `2` betekent dat de replica achterloopt,
en `1` betekent een fout of een nieuwere replica. Stel voor `--apply` ook `images`
in als mapping van exact productiebuildnummer naar image-referentie met vaste
SHA-256-digest, en `replicaUpdate` als argumentenlijst voor de bestaande
deploymentprocedure op de replicahost. Neem `{image}` eenmaal op als apart
argument. Die procedure moet de replica-opslag en replicatieconfiguratie
bewaren en een herstelpad bieden bij een mislukte deploy. Voor WARCO is het
uitleesdoel van die replica de actuele replica op poort 4900 met database `data_Warco`. Gebruik productie
uitsluitend als versiebron. Na de update controleert het script opnieuw de
replica-engineversie. Controleer de voortgang van de continue replicatie in
HFSQL Control Center voordat je een Portal-sync start.

Controleer bij achterlopende data ook de replicatiestatus, het doeladres en eventuele replicatiefouten in HFSQL Control Center op productie. In november 2026 waren de statussen op de Warco-replica achterhaald terwijl productie nieuwe omschrijvingen had. Een geslaagde readerexport kan in die situatie nog oude waarden bevatten. Vergelijk na herstel één gewijzigde status uit WERK of een actuele projectfiche tussen productie en de replica, en voer daarna de Portal-sync uit. De exacte acties voor een automatische replica-update zijn afhankelijk van de uitgerolde HFSQL-versie en deploymentprocedure; een geslaagde automatische engine-update is nog niet bevestigd.

## 3. Resultaat bekijken

De test haalt maximaal vijf records op:

```sh
python3 -m json.tool ~/plenion-reader/data/projects-test.json
```

Alle records ophalen, maximaal 20.000:

```sh
cd ~/plenion-reader
sudo ./plenion.sh read
python3 -m json.tool data/projects.json
```

Het bestand bevat `source_id`, `number`, `customer_id`, `name`, `description` en `created_at`. De gebruikte SELECT komt uit de aangeleverde Central Data Platform-code. Kolomnamen moeten overeenkomen met jouw Plenion-versie. Meerdere versies van een project kunnen afzonderlijke records zijn; dit script maakt daar nog geen selectie in. `truncated: true` betekent dat de limiet bereikt is en het resultaat geen volledige export is. `fetched_at` is het ophaalmoment, niet het backupmoment of bewijs dat de bron actueel is.

Bij een leesfout blijft het vorige uitvoerbestand bewaard. De reader schrijft geen gegevens naar HFSQL: hij voert één vaste SELECT uit, of vraagt catalogusmetadata op. Gebruik een databaseaccount met uitsluitend leesrechten om dat ook op de server af te dwingen. De optionele ODBC-instelling voor alleen-lezenmodus wordt niet vóór de aanmelding gezet: deze blokkeerde de aanmelding in de geteste HFSQL 28 / Linux-driver 31-combinatie. Zonder die instelling lukten aanmelden, lezen en afsluiten op de fysieke x86-64-Q-box.

### Tekstcodering en accenten

De standaardcodering voor opgehaalde tekst is UTF-8. Sommige HFSQL-bronnen leveren via de ANSI-ODBC-interface Windows-1252. Een test met vijf records kan slagen terwijl een volledige leesactie pas bij een later accent vastloopt.

Wijzig alleen de tekstcodering, als gebruiker `loxberry`:

```sh
cd ~/plenion-reader
./plenion.sh encoding
```

Vul `cp1252` in als de bron Windows-1252 gebruikt. Dit bewaart server, database, account en wachtwoord; het wachtwoord wordt niet opgevraagd of getoond. Een ongeldige codering wordt geweigerd voordat de configuratie wordt opgeslagen. Een bestaande coderingskeuze blijft bij `configure`, `database` en een pakketupdate behouden. Er is voor deze configuratiewijziging geen nieuwe containerbuild nodig.

Voer daarna `sudo ./plenion.sh read` uit en controleer enkele bekende namen met accenten tegenover Plenion. Windows-1252 is geen automatische terugvaloptie: de bron moet deze codering daadwerkelijk gebruiken. De reader blijft strikt decoderen, vervangt of negeert geen ongeldige bytes en schrijft het uiteindelijke JSON-bestand altijd als UTF-8. Bij een fout wordt geen gedeeltelijk resultaat gepubliceerd.

### Op de Q-box controleren of alle records per status zijn uitgelezen

Deze controle draait in de reader. Je hoeft geen SQL in Control Center uit te voeren. De gewone `read`-export bevat nog geen statusveld: de audit leest de status op het controlemoment uit dezelfde ingestelde database en vergelijkt de record-IDs met het bestaande `data/projects.json`.

Bekijk eerst de werkelijke kolomnamen:

```sh
cd ~/plenion-reader
sudo ./plenion.sh columns
```

Dit voert alleen `SELECT * FROM PROJ WHERE 1=0` uit en beschrijft de kolommen, zonder projectinhoud op te halen. Gebruik `sudo ./plenion.sh columns BSRT` om alleen de kolomnamen van een andere tabel te bekijken. Deze tabelkeuze verandert de projectexport niet. Zoek de echte statuskolom of laat de kolomlijst controleren. De reader raadt geen veldnamen of statuslabels. Als de status een verwijzing naar een andere tabel is, toont de audit de ruwe code; een naam uit het Plenion-scherm vereist dan nog de bevestigde relatie.

Lees opnieuw en controleer vervolgens met de exacte kolomnaam (vervang `STATUSKOLOM`):

```sh
sudo ./plenion.sh read
sudo ./plenion.sh audit STATUSKOLOM
```

De reader toont per statuswaarde het aantal databaserecords, hoeveel van die IDs in de export aanwezig zijn en hoeveel ontbreken. NULL, lege en andere waarden blijven afzonderlijke groepen. Het rapport staat in `data/audit-status.json`; configuratie en projectexport worden niet overschreven. Behandel ook dit rapport als bedrijfsinformatie.

De audit vergelijkt de IDs zelf en controleert dubbele export-IDs, gewijzigde projectnummers, afkapping en extra/ontbrekende records. Gelijke totaalaantallen zijn dus niet voldoende. Exitcode 0 betekent overeenstemmende IDs/projectnummers, 2 betekent een afwijking en 1 een uitvoeringsfout. Een afgekapt auditresultaat wordt geweigerd. De limiet blijft 20.000 bronrecords.

Deze controle telt **alle records en versies** in `PROJ`, zonder statusfilter. Hij selecteert niet automatisch de actieve revisie of het dagboek Projecten/Offertes. Statuswaarden komen uit de huidige database; ze bewijzen geen historische status in een oudere export en controleren niet de overige tekstvelden. Wijzigingen in de database tussen `read` en `audit` kunnen verschillen veroorzaken. Gebruik dezelfde database en vergelijk in Plenion dezelfde versie- en dagboekselectie. De audit verandert geen HFSQL-data en uploadt niets naar Portal.

## Wat dit al doet en wat nog niet

De basisopdracht read maakt alleen een lokale export. Gebruik portal voor het uitgebreide JSON-formaat met status- en projectmapvelden. De bedrijfsselectie en groepering gebeuren in Cohvera. Automatische HTTPS-upload is optioneel via sync en auto-install, zoals hieronder beschreven.

De gedownloade driver 31 is **x86-64**, vastgesteld aan het ELF-bestand. Op een x86-64-Q-box draait hij native in Docker; op een ARM64-Q-box is QEMU-emulatie nodig. Dit is geen native ARM-driver. Python 3.11 op de Q-box is voldoende voor de configuratie; de driver en zijn libraries draaien samen in de container. De driver wordt rechtstreeks van de leverancier gedownload, niet meegestuurd in Git.

Bronnen: [officiële Linux-ODBC-documentatie](https://doc.pcsoft.fr/fr-FR/?9000160), [officiële HFSQL-downloads](https://download.windev.com/fr/download/packs/HFSQL/2026.awp). Gecontroleerde download: `wxpack_iodbclinux316017.zip`, SHA-256 `127eb0c57882d474d4b8e964fd0cbb89edf44e3c20f2f5b96f74f1fad9e1e3ef`.

## Als iets niet lukt

- `exec format error`: emulatie ontbreekt; voer de QEMU-installatiestappen hierboven uit.
- `permission denied` bij Docker: gebruik `sudo` voor `install`, `check`, `test` en `read`; configureer als loxberry.
- `Connection refused`/timeout: controleer het serveradres en of de Q-box die server op poort 4900 kan bereiken. Dit staat los van de verbinding van je Mac naar de Q-box.
- `Aanmelden bij HFSQL mislukt`: de poort is bereikbaar; controleer HFSQL-databasenaam, login en servercompatibiliteit. Alleen de foutcodes worden getoond, zodat driverdiagnostiek geen wachtwoord lekt.
- `Projecten lezen mislukt`: controleer of deze database `PROJ` en de zes opgegeven velden bevat en de gebruiker leesrechten heeft.
- Melding na 90 seconden (120 seconden voor de gecombineerde portaalexport): de reader is door het begeleidende proces gestopt; het vorige resultaat is behouden.
- `configuration_validation` / `ValueError`: vergelijk de geselecteerde Portal-velden met de gemelde PROJ-kolommen én met `hfsql-columns.json` in beide repositories. Reader 3.12.3 bevat ook `CalcPrijs` en meldt concretere configuratiefouten. Werk zowel het hostscript als de Docker-image bij.
- Bij een ontbrekende route of een gewijzigd replica-IP: controleer het ingestelde HFSQL-doel, `ip route get REPLICA_IP` en `nc -vz -w 3 REPLICA_IP 4900` vanaf de Qbox. Een geslaagde TCP-test bevestigt bereikbaarheid van de poort; voer vervolgens `sudo ./plenion.sh test` uit om de databaseaanmelding en leesrechten te testen.
- Een verkeerd tijdstip op de Qbox kan een nieuwe bronstand ongeldig maken. Controleer `date -Is` en `timedatectl status`; activeer indien nodig NTP met `sudo timedatectl set-ntp true` en wacht op een gesynchroniseerde klok.
- Tekstcoderingsfout: stel de juiste broncodering in met `./plenion.sh encoding`; controleer ook de volledige export en niet alleen de eerste vijf records.

Deze eerste versie accepteert geen puntkomma in verbindingswaarden (ook niet in het wachtwoord); de configuratie meldt dat expliciet.

Driver apart controleren: `sudo ./plenion.sh check`. Deze controle maakt geen verbinding met een database.

## Uitgevoerde controles

Lokaal getest op 13 oktober 2026: officiële ZIP gedownload en hash gecontroleerd; image gebouwd voor linux/amd64 op een ARM Docker-host; driver geladen en ODBC-omgeving aangemaakt met alleen-lezenbestandssysteem en een niet-rootgebruiker; iODBC bereikt een lokale testserver en meldt een afgebroken verbinding correct; negen Python-tests geslaagd voor verbindingswaarden, private atomische uitvoer , poortvalidatie de timeoutafhandeling, catalogus-aanroep en behoud van accountconfiguratie. Nog niet getest: authenticatie en echte projectresultaten van jouw HFSQL-server, of uitvoering op de fysieke LoxBerry.

## Een bestaand pakket bijwerken

Praktijktest op 18 oktober 2026: de beheerder bevestigde aanmelden, een test met vijf records en een volledige export zonder afkapping op een fysieke x86-64-Q-box met HFSQL 28 en driver 31. Dit vereiste het weglaten van de vooraf ingestelde alleen-lezenoptie en `encoding: cp1252` voor de opgehaalde tekst. Deze controle bevestigt het lezen naar lokaal JSON; vergelijking van accenten met de bron en integratie met Portal blijven aparte controles.

Voor een bestaande installatiemap en een werkende checkout op de Qbox heeft de updater vanuit die checkout de voorkeur. Hij bouwt eerst een kandidaatimage, test de driver, gebruikt de synclock en bewaart de oude bestanden en image:

```sh
sudo python3 scripts/install_reader.py --target /opt/loxberry/plenion-reader
```

Gebruik het werkelijke doelpad uit `WorkingDirectory`. Bij een update via het zelfstandige tar-archief kopieer je het nieuwe pakket opnieuw met de Mac-opdracht hierboven. Controleer op de Qbox eerst waar de bestaande service draait en wacht tot een eventuele sync klaar is. Voor Warco:

```sh
systemctl show cohvera-reader-sync.service -p WorkingDirectory
cd /opt/loxberry/plenion-reader
tar -xzf ~/cohvera-plenion-reader.tar.gz
sudo ./plenion.sh install
sudo systemctl start cohvera-reader-sync.service
sudo journalctl -u cohvera-reader-sync.service -n 40 --no-pager
```

Het archief bevat geen `data`-map, dus je bestaande configuratie en opgehaalde projecten worden behouden. De container moet opnieuw gebouwd worden met `install`. Voer `configure` of `upload-config` alleen uit als de bestaande instellingen moeten veranderen. Als een nieuwe readerfunctie een API-wijziging vereist, rol dan eerst de Portal-update uit.

### Debian 13: docker.io geïnstalleerd, docker-commando ontbreekt

Installeer ook `sudo apt-get install -y docker-cli`. Debian 13 verpakt de client apart. Controleer daarna `sudo docker version` en start `sudo systemctl enable --now docker`. Herhaal vervolgens `sudo ./plenion.sh install`. Zie https://packages.debian.org/trixie/admin/docker-cli.


## Projectstatussen opzoeken

Na installatie van dit pakket:

```sh
sudo ./plenion.sh statuses
```

Dit leest alleen `WECLEUNIK, CODE, OMSCHR1` uit `WERK WHERE TYPE='PRS'`.
Het toont de status-ID, code en omschrijving en bewaart ze apart in
`data/project-statuses.json`. De bestaande `data/projects.json` blijft behouden.
Een leeg, afgekapt of dubbelzinnig overzicht vervangt de vorige statuslijst niet.

De historische NAS-mapping in plenion-central-data-platform
(commit `c4f0752286931e4fe5100c01c7d975dd1386cb5c`,
`datahub/backend/src/nas-project-mapping.js`) koppelt `PROJ.STAT`
aan `WERK.WECLEUNIK` binnen type `PRS`. Gebruik de IDs en omschrijvingen
uit de eigen database; IDs uit Tomme mogen niet als vaste Warco-mapping worden gebruikt.
Dit commando wijzigt nog geen projectselectie en uploadt niets naar Portal.

## Algemeen JSON-bestand voor Cohvera

Voer `sudo ./plenion.sh portal` uit. Het resultaat staat in
`data/portal-projects.json`. Dit bestand bevat de geselecteerde projectrecords met de
status-ID, code, omschrijving, VersieAf, UITWIP, IDProjectMap, ProjectMap,
BSRTCD en VersieNr (schema_version 3). De reader kiest geen bedrijf of statusfilter.
De query haalt actuele hoofdprojectmappen op (ProjectMap=1, VersieAf=0, geen parent)
en al hun direct gekoppelde records, ongeacht status en Uit WIP. Historische
hoofdversies, losse records zonder projectmap en wezen worden niet geselecteerd.
Historische versies van gekoppelde documenten blijven wel behouden.

Ook DatCre, CDATUM, DatumPlanning, Deadline, Oplevering, StatDat, DATUMUITWIP,
DatumVerkocht, FAK_FakNr, FAK_CDatum en FAK_AfDatum worden meegestuurd. Portal toont
bronwaarden zonder een werkelijke start, betaling of garantie-einde te veronderstellen.
De bestaande basisexport blijft behouden. De limiet blijft 20.000 records / 20 MB;
een afgekapt resultaat wordt niet geüpload. Een fout behoudt de vorige import.

Update **eerst Portal inclusief de migratie en API/web**, daarna deze reader.
Portal moet v3 ondersteunen. De eerste v3-import vormt een uitgangssituatie;
volgende imports registreren verschillen onder Updates. Downgraden naar v2 na
v3 wordt door Portal geweigerd. De bestaande 15-minutentimer blijft actief.

Kopieer het bestand naar je Mac:
```sh
scp loxberry@10.121.15.44:~/plenion-reader/data/portal-projects.json ~/Downloads/
```
Selecteer het juiste bedrijf in Cohvera en open Projecten → Projecten uit
Plenion importeren. Cohvera bepaalt de bedrijfsregels. Bedrijfsprofielen en statusselectie worden uitsluitend in Cohvera beheerd. De export mag maximaal 24 uur oud
zijn. De opdracht portal maakt alleen het bestand. Voor automatische upload zie hieronder.

## Voertuigen uit RESOURCE meesturen

De onderstaande voertuigfunctionaliteit is lokaal gebouwd en getest in reader 3.12.3. De broncode van de voertuigreader moet nog afzonderlijk naar GitHub worden gepubliceerd. Gebruik het lokaal gebouwde readerpakket voor deze functie zolang de code-update nog niet is gepubliceerd.

Maak op de reader als `loxberry` het bestand `data/vehicle-options.json`. Neem de filterkolom en code over die in HFSQL de voertuigrecords aanduiden. Gebruik voor een numerieke code een JSON-getal. `Restype`, `Soort` en `Voertuig` zijn beschikbare filterkolommen. Gebruik `omschr` als de nummerplaat in de omschrijving staat, bijvoorbeeld `Bestelwagen 1-ABC-123`. De reader houdt de volledige omschrijving bij en haalt de plaat eruit. Voor een afzonderlijk nummerplaatveld kies je `Rescode` of `ExternalCode`.

```json
{
  "filterColumn": "Restype",
  "filterValue": "BEVESTIGDE_CODE",
  "plateColumn": "omschr"
}
```

Sinds reader 3.12.2 is ook onderstaande selectie beschikbaar. Die neemt numerieke codes met voorloopnullen mee. Warco heeft bevestigd dat nummerplaten in `omschr` staan.

```json
{
  "filterColumn": "Rescode",
  "filterValue": "digits",
  "plateColumn": "omschr"
}
```

**Openstaande controle bij Warco (16 december 2026):** volgens de Plenion-lijst Voertuigen zijn 19 voertuigen in gebruik; de numerieke selectie bevat ook historische of andere resources. De exacte selectie van het scherm is nog onbevestigd. Vergelijk op de replica via HFSQL Control Center één voertuig uit die lijst met één voertuig buiten de lijst:

```sql
SELECT IDResource, Rescode, Restype, Soort, Voertuig, STATUS
FROM RESOURCE
WHERE omschr IN ('OMSCHRIJVING ACTIEF VOERTUIG', 'OMSCHRIJVING OUD VOERTUIG')
```

Vervang beide omschrijvingen door de exacte fichetekst. Vergelijk de geselecteerde IDs daarna met alle 19 voertuigen in Plenion. De betekenis van `STATUS` en de eventuele combinatie van filters zijn nog te bevestigen; de reader ondersteunt op dit moment één selectiecriterium en heeft nog geen aparte actief/inactief-filter.

Bekijk de lijst lokaal met `sudo ./plenion.sh vehicles`. De normale portaalexport neemt daarna de voertuig-ID, nummerplaat, omschrijving en volgende keuringsdatum mee. Een voertuig zonder herkenbare nummerplaat in de omschrijving verschijnt met een lege nummerplaat. Bij een leesfout bij voertuigen gaat de projectexport door en staat de reden in het Qbox-log. Het voertuigoverzicht kan daardoor achterlopen op de nieuwe projectstand. Werk de Portal-API en webapp bij voordat je de gecombineerde import gebruikt.

Controleer na de normale sync de bevestiging `Cohvera bevestigt … voertuigen` in het servicejournaal. Kies in Portal Warco en open **Tools & Solutions → Middleware & Integrations → Plenion-connector → Voertuigenimport**. Als je in Autokeuringen eerder voor Overnemen in Portal gekozen hebt, gebruikt het tv-scherm die handmatig beheerde lijst.

## Automatisch elke 15 minuten naar Cohvera

Werk eerst Portal bij. De API biedt POST /api/integrations/qbox/plenion/reader-projects
aan via Caddy. Deze route gebruikt dezelfde import en bedrijfsfilters als de handmatige upload.

### Op de Portal-server

Zet in /root/Portal/.env:

    QBOX_IMPORT_KEY_QHOME=<unieke sleutel voor Q-Home>
    QBOX_IMPORT_KEY_TOMME=
    QBOX_IMPORT_KEY_WARCO=

Gebruik een willekeurige sleutel van 43–128 tekens (letters, cijfers, underscore, streepje),
bijvoorbeeld lokaal gegenereerd met:

    python3 -c 'import secrets; print(secrets.token_urlsafe(32))'

Bewaar die uitsluitend in de serverconfiguratie en op de Q-box; niet in Git of chat.
Genereer voor ieder actief bedrijf een verschillende sleutel; laat ongebruikte sleutels leeg.
Op de Q-box vul je uitsluitend de sleutel van het gewenste doelbedrijf in.
Cohvera bepaalt het bedrijf uit die sleutel, niet uit het JSON-bestand.
QBOX_IMPORT_API_KEY met QBOX_IMPORT_COMPANY blijft optioneel beschikbaar voor oudere
connectoren. Behoud die instellingen zolang een bestaande connector ze gebruikt.
Gebruik een sleutel nooit voor verschillende bedrijven; Cohvera weigert die configuratie.
QHOME en WARCO hebben een reader-importprofiel; uitvoering is code 07. Voor TOMME
moeten de bedrijfsregels eerst in Portal worden ingesteld. Sleutelwijzigingen vereisen een nieuwe API-container.
Bouw de bijgewerkte Portal API en hermaak de container om de env te laden:

    cd /root/Portal
    docker compose -f docker-compose.yml -f docker-compose.warehouse.yml up -d --build api

### Op de Q-box

Update het readerpakket zoals hierboven. Voer daarna als loxberry de uploadconfiguratie uit:

    cd ~/plenion-reader
    ./plenion.sh upload-config

Het HTTPS-adres is standaard https://portal.cohvera.be; je hoeft het niet in te vullen.
Een eerder ingesteld afwijkend adres blijft behouden. Vul optioneel het ZeroTier-IP
van de **Portal-server** in (niet dat van de Q-box), en de bedrijfskey.
Enter behoudt een bestaande route/key; /direct schakelt terug naar internet.
Bij een eerste configuratie betekent een lege route direct via internet.
data/upload.json wordt met rechten 600 opgeslagen.

Vind het ZeroTier-IP op de Portal-server zelf, bijvoorbeeld met:

    ip -4 -o addr show | awk '$2 ~ /^zt/ {print $2, $4}'

Neem alleen het IP over, zonder /24 of ander prefix. Beide machines moeten dat
ZeroTier-netwerk kunnen bereiken en de Portal-server moet HTTPS op poort 443
accepteren. De connector verbindt met dat IP, maar houdt portal.cohvera.be als
HTTP Host en TLS-servernaam: certificaatcontrole blijft ingeschakeld. Bij een
onbereikbare ZeroTier-route wordt niet automatisch naar internet teruggevallen.
Meerdere ZeroTier-adressen worden niet automatisch gekozen; kies het netwerk
waartoe beide machines toegang hebben. Zonder ZeroTier op de Portal-server kun
je de bestaande directe HTTPS-route blijven gebruiken.

Alleen voor een afwijkende installatie kun je het adres expliciet instellen:

    ./plenion.sh upload-config --portal-url https://ander-portaal.example

Updates veranderen de bestaande timer niet. Een actieve timer blijft elke 15
minuten de scripts uit dezelfde installatiemap uitvoeren.
De bestaande HFSQL-configuratie blijft behouden. De API kiest het bedrijf.

Test één volledige export en upload:

    sudo ./plenion.sh sync

Wacht op "Cohvera bevestigt ... projecten ... voor QHOME". Activeer daarna:

    sudo ./plenion.sh auto-install
    systemctl list-timers cohvera-reader-sync.timer

De timer draait op minuut 00, 15, 30 en 45, met maximaal 15 seconden spreiding.
Na een gemist tijdstip door uitschakeling volgt één inhaalrun. Iedere run maakt
een nieuwe export; bij een leesfout wordt het vorige bestand niet alsnog verstuurd.
TLS-certificaten worden gecontroleerd, redirects worden geweigerd en de sleutel
wordt alleen in een HTTP-header verstuurd. Een mislukte upload wordt bij de volgende
cyclus opnieuw geprobeerd met een nieuwe export.

### Controle en beheer op de Q-box

    sudo journalctl -u cohvera-reader-sync.service -n 60 --no-pager
    systemctl status cohvera-reader-sync.timer --no-pager

Eenmalig uitvoeren of uitschakelen:

    sudo systemctl start cohvera-reader-sync.service
    sudo systemctl disable --now cohvera-reader-sync.timer

Gebruik deze timer niet tegelijk met een oudere connector die dezelfde projecten
naar hetzelfde doelbedrijf stuurt. De timer draait als root om Docker te kunnen
starten; het databaseleesproces in Docker blijft draaien als eigenaar van
data/connection.json. De 15-minutencyclus leest de ingestelde HFSQL-server:
als die alleen dagelijks uit een backup ververst wordt, blijft de broninhoud
dagelijks ververst. Uploadfrequentie verandert dat niet.

### Status in Middleware

De reader meldt bij `sync` de start, het resultaat van uitlezen en het resultaat van uploaden aan Portal. Open daar **Tools → Middleware & Integrations → Q-box-connector** voor het geselecteerde bedrijf. Dezelfde bedrijfs-API-key bepaalt de bestemming van projecten én statusmeldingen. De bestaande HTTPS- of ZeroTier-route blijft gelden.

Installeer eerst de bijgewerkte Portal-versie inclusief de database-migratie `20261023100000_qbox_monitoring`. Werk daarna de reader bij volgens [Een bestaand pakket bijwerken](#een-bestaand-pakket-bijwerken).

Een al geïnstalleerde timer blijft de bijgewerkte `sync.py` elke 15 minuten uitvoeren. Controleer met `systemctl list-timers cohvera-reader-sync.timer`; op een nieuwe installatie activeer je hem met `sudo ./plenion.sh auto-install`. De configuratie in `data/` blijft behouden.

Statusmeldingen gebruiken `POST /api/integrations/qbox/reader-status`. Bij uitval bewaart `data/reader-status-outbox.json` maximaal 100 meldingen voor een latere poging (maximaal 29 dagen). Mislukte statusrapportage blokkeert de projectupload niet. Reader 3.10 voegt gevalideerde diagnosecodes toe, ook bij fouten tijdens het ophalen van sync-aanvragen. Deploy vóór de readerupdate de Portal-migratie `20261124120000_qbox_connection_diagnostics`, API en web. `portal` alleen maakt een export; statusrapportage hoort bij `sync`.

#### Diagnose van een mislukte synchronisatie

Op de Qbox toont `sudo ./plenion.sh debug` de laatste poging en de laatste fout.
De reader bewaart deze afgeschermd in `data/last-sync.json` en
`data/last-sync-failure.json`. Je ziet de poging-ID, laatste stap, looptijd,
en waar beschikbaar de HTTP-status, ODBC `SQLSTATE` en native foutcode.
De bestanden bevatten geen credentials of projectrecords. Als de service
abrupt is gestopt, blijft de laatst begonnen stap zichtbaar zonder eindresultaat.

Bekijk voor de volledige chronologie beide systemd-services:

```sh
sudo journalctl -u cohvera-reader-sync.service -u cohvera-reader-command.service -n 150 --no-pager
```

Op de Portal-server zoek je het volledige `runId` uit `debug` in de API-logs:

```sh
docker compose logs --since 30m api | rg 'VUL_HIER_HET_RUN_ID_IN'
```

De bijgewerkte API logt onder `QboxReader` de route, duur, HTTP-status en
eventuele Prisma-code, zoals `P2028`. Daarmee kun je een uploadfout koppelen
aan één poging. Voor die koppeling moeten reader en Portal-API bijgewerkt zijn.

Vanaf reader 3.11 verschijnen herkenbare fouten uit de twee sync-services ook
onder **Verbindingsdiagnose → Qbox-journaal**. Bij de eerste uitlezing zoekt de
reader in maximaal 5000 lokale journaalregels van de laatste 48 uur. Hij stuurt
de oorspronkelijke tijdstippen en veilige foutcodes door. Portal toont 50
meldingen per pagina. De ruwe tekst en credentials blijven op de Qbox.
Om het journaal meteen te doorzoeken, voer `sudo ./plenion.sh journal-sync` uit.
De volgende automatische sync probeert opnieuw als Portal onbereikbaar is.
Rol eerst de Portal-API en webapp met journaalondersteuning uit.

Reader 3.2 ondersteunt extra kolomselectie per bedrijf via Middleware. De 24 basisvelden en de bestaande selectie van projecten blijven behouden. Zie [HFSQL_COLUMNS.md](HFSQL_COLUMNS.md) voor beschikbare velden, installatie en foutafhandeling.

Voor bestaande installaties heeft `sudo python3 scripts/install_reader.py --target "$HOME/plenion-reader"` vanuit de repository de voorkeur boven het overschrijven met tar: deze updater controleert eerst de kandidaatimage en bewaart een reservekopie. Deploy eerst de bijbehorende Portal-update.


### Reader 3.4: starten vanuit Portal

Deploy eerst de Portal-migratie `20261023140000_qbox_sync_requests`, API en web.
Werk daarna de bestaande Q-box bij met `scripts/install_reader.py --target "$HOME/plenion-reader"` (sudo).
Bij een bestaande sync-service en uploadconfiguratie installeert de updater ook
`cohvera-reader-command.timer`. Nieuwe installaties krijgen beide timers via `sudo ./plenion.sh auto-install`.
Bij een handmatige tar-update kun je de nieuwe timer activeren met `sudo python3 sync.py install-command-timer`.

De nieuwe timer vraagt elke 30 seconden via de bestaande HTTPS/ZeroTier-route en bedrijfskey
of er een sync-aanvraag klaarstaat. Deze controle leest geen HFSQL-projecten.
De knop in Middleware wordt beschikbaar na de eerste controle. Sla gewijzigde selecties eerst op.
Een aanvraag blijft bij netwerkuitval klaarstaan; meerdere klikken worden samengevoegd.
Er worden uitsluitend sync-aanvragen verwerkt, geen shellcommando's vanuit Portal.
De bestaande upload-lock voorkomt gelijktijdige exports. Een mislukte poging verschijnt
in het synchronisatielog en wordt niet eindeloos herhaald; de gewone kwartiersync blijft actief.

Controle: `systemctl list-timers cohvera-reader-command.timer`.
Log van handmatig aangevraagde syncs: `sudo journalctl -u cohvera-reader-command.service -n 100 --no-pager`.
