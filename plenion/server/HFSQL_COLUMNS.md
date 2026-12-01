# Kolomkeuze via Middleware (reader 3.2)

## Herkomst en bereik

De openbare [Plenion FAQ](https://www.plenion.be/faq) verwijst voor technische integratiedetails naar Plenion/support. Er is bij deze implementatie geen openbare, volledige HFSQL-datadictionary gevonden. De catalogus is gebaseerd op de PROJ-kolommen die bij de bestaande installatie zijn opgevraagd. De Nederlandse labels zijn werkbeschrijvingen, geen bevestiging van de exacte boekhoudkundige betekenis.

`hfsql-columns.json` bevat de optionele PROJ-kolommen: relaties, adres, referenties, offertes, facturatie, planning en notities. Portal en reader hebben dezelfde allowlist. Nieuwe ondersteunde velden moeten in beide catalogi worden toegevoegd en getest. Geen vrije SQL, `SELECT *` voor projectinhoud, wachtwoorden of personeelsgegevens. De 24 bestaande velden blijven verplicht, zodat status, relaties, versies en datums niet verdwijnen. `WERK` blijft alleen de bestaande statuslookup leveren.

## Prijs calculatie project (reader 3.12)

`CalcPrijs` is beschikbaar onder Offertes als ‘Prijs calculatie project’. De reader leest `PROJ.CalcPrijs` als brontekst of null voor ieder geselecteerd project en gekoppeld document. Portal gebruikt uitsluitend het bedrag op de actuele offerte zelf voor de offertewaarde exclusief btw; projectmapbedragen en afgesloten versies worden niet bijgeteld. Er wordt geen offertetotaal uit artikellijnen berekend.

Werk eerst de reader bij (inclusief `hfsql-columns.json` in de Dockerimage en het losse `sync.py`), publiceer de bijbehorende Portal-wijziging en vink daarna het veld aan onder Tools → Middleware → Q-box → Extra exportgegevens → Offertes voor elk gewenst bedrijf. Sla op en voer een volledige sync uit. Een oudere image kent het veld niet en stopt de export wanneer het al geselecteerd is; voer de readerupdate dus eerst uit.

De Q-box vraagt dagelijks via `SELECT * FROM PROJ WHERE 1=0` uitsluitend kolommetadata op. Er worden daarbij geen records gelezen. De aanwezige namen worden met de bedrijfskey gemeld; alleen aanwezige én ondersteunde kolommen zijn selecteerbaar. De selectie geldt voor alle records in de bestaande export: hoofdprojecten en hun gekoppelde documenten. De bestaande WHERE-clausule en bedrijfsfilters blijven ongewijzigd.

## Werking

1. Portalbeheerder of gebruiker met `projects.manage` kiest onder Tools → Middleware → Q-box de extra velden voor het geselecteerde bedrijf.
2. De reader vraagt vóór iedere sync de actuele configuratie op via `POST /api/integrations/qbox/reader-config`. De server kiest het bedrijf uitsluitend uit de key.
3. De reader valideert catalogus, metadata en configuratieversie, schrijft `data/reader-options.json` met de juiste bestandseigenaar en voert de read-only query uit.
4. Extra waarden komen onder `extra_fields` per JSON-record. Portal bewaart deze in `sourceExtraFields` voor het hoofdproject en `extraFields` voor documenten. Je ziet ze bij Gegevens uit Plenion of het gekoppelde document.
5. Na geslaagde upload bewaart de Q-box lokaal de toegepaste configuratieversie. Deze bevestiging gaat bij de volgende configuratie-opvraag naar Portal; er kan dus één syncinterval vertraging zitten op de weergave.

Extra waarden blijven brontekst of null: geen automatische valuta-, tijdzone- of klantnaamconversie. Lokale titel, eigenaar en andere lokale velden worden niet overschreven. Uitgevinkte extra waarden verdwijnen bij de volgende volledige import uit de opgeslagen brongegevens; HFSQL wordt nooit gewijzigd. Een export blijft maximaal 20 MB en 20.000 records; een extra veld maximaal 16.000 tekens. Een te grote/onvolledige export of mislukte configuratie-opvraag stopt de sync, zonder de vorige bronstand te vervangen. Configureer bij omvangrijke notitievelden eerst een beperkte selectie.

## Bijwerken

Deploy eerst Portal met migratie `20261023120000_qbox_columns` en herbouw API én web. Werk daarna de bestaande installatie op de Q-box bij, vanuit de repository:

```sh
git pull --ff-only
sudo python3 scripts/install_reader.py --target "$HOME/plenion-reader"
cd "$HOME/plenion-reader"
sudo ./plenion.sh sync
```

De updater bouwt een kandidaatimage en test driverinitialisatie als de eigenaar van de HFSQL-configuratie. Daarna neemt hij hetzelfde slot als de sync, maakt een reservekopie en activeert scripts/image samen. Bij een normale activatiefout worden bestanden en image teruggezet. Het is geen garantie tegen stroomuitval midden in de activatie; het geprinte backuppad en de backuptag blijven beschikbaar voor herstel. Een draaiende sync laat de updater veilig stoppen: probeer daarna opnieuw.

De data-map en credentials worden niet vervangen. De bestaande timer wordt niet aan- of uitgezet. Een bestaande service krijgt een timeout van 480 seconden voor metadata/configuratie en export. Voor een installatie zonder timer: `sudo ./plenion.sh auto-install`. De updater vereist een al bestaande standalone installatie; voor eerste installatie geldt README.md.

Het portaal voert geen remote shellcommando's uit en downloadt geen ongecontroleerde software naar de Q-box. Scriptupdates blijven een expliciete lokale installatie. Kolomkeuzes worden daarna automatisch opgehaald.

## Status en Uit WIP (reader 3.3)

Middleware biedt per bedrijf **Alle statussen** of meerdere gekozen statuscodes, plus **Uit WIP: maakt niet uit / alleen uit (0) / alleen aan (1)**. Status en Uit WIP worden met EN gecombineerd. Geen gekozen statuscodes betekent alle statussen; de UI voorkomt een lege keuze in de stand ‘Alleen gekozen statussen’.

De reader meldt de PRS-statuscodes en labels uit WERK; deze worden net als de PROJ-metadata dagelijks ververst. Een nieuwe statuslijst kan lokaal direct worden opgehaald met `sudo ./plenion.sh statuses`, gevolgd door een sync. De labels/codes verschillen per bedrijf. Er worden geen vaste status-ID's in de query gezet.

De SQL-filter geldt uitsluitend voor het hoofdproject. Voor een kindrecord gebruikt de query de status en UITWIP van zijn hoofdproject. Alle gekoppelde offertes/facturen en historische documentversies blijven aanwezig, onafhankelijk van hun eigen status/vinkjes. De bestaande eis ‘actuele projectmap als hoofdrecord’ blijft gelden. Een standalone offerte zonder projectmap wordt hierdoor niet toegevoegd.

Zonder filter blijft de bestaande volledige dossierselectie behouden. Met bijvoorbeeld `statusCodes: ["07"]` en `outOfWip: "off"` worden alleen hoofdprojecten in status 07 met UITWIP=0 opgehaald, met hun documenten. `outOfWip: "on"` selecteert UITWIP=1; het betekent niet automatisch gefactureerd of betaald.

Deploy eerst de aanvullende Portal-migratie `20261023130000_qbox_filters` en API/web, daarna reader 3.3. De keuze verschijnt pas nadat deze reader zijn statuslijst heeft gemeld. Exports dragen de gebruikte selectie en configuratieversie. Portal weigert een afwijkende/verouderde selectie voordat projecten worden aangepast. Een geslaagde lege selectie kan dus alle Plenion-hoofdprojecten uit de actuele importlijst halen, maar verwijdert geen databaseprojecten, taken of Plenion-records. Bij terugschakelen naar alle statussen komen beschikbare dossiers bij de volgende sync terug.

De bestaande schermfilters van Projecten (standaard ‘In uitvoering’) en TV blijven apart gelden. Gebruik ‘Alles’ bij Projecten om alle geïmporteerde fasen te zien. Afwezigheid uit de readerselectie wordt niet als bewezen afsluiting geïnterpreteerd.

## Prospect of klant (reader 3.5)

Middleware biedt **Alle / Prospect / Klant**, gecombineerd met status en Uit WIP via EN.
Prospect selecteert hoofdprojecten met `PROJ.IDProsPect > 0`; Klant selecteert hoofdprojecten met `PROJ.KLCLEUNIK > 0`. Nul en NULL gelden als geen nummer. Als beide nummers aanwezig zijn, voldoet het project aan beide keuzes. Alle gekoppelde documenten blijven mee opgehaald op basis van het hoofdproject.

De filter wordt als `relationshipType: "prospect"` of `"customer"` in de bestaande JSON-configuratie bewaard; Alle laat dit veld weg. Een extra databasemigratie is niet nodig. Reader 3.5 en de benodigde gemelde PROJ-kolom zijn vereist voordat deze selectie kan worden opgeslagen. Werk API/web en de Q-box-reader bij en synchroniseer eerst om de readerversie en metadata te melden.

## Filter in Projecten (reader 3.6)

De pagina Projecten biedt eveneens Alle / Prospect / Klant. Dit filter werkt op de reeds geïmporteerde hoofdprojecten en combineert met de overige overzichtsfilters en CSV-export. Projecten zonder ontvangen nummer voldoen niet aan een specifieke relatiekeuze; Alle blijft ze tonen. Beide aanwezige nummers laten een project aan beide keuzes voldoen.

Reader 3.6 neemt `IDProsPect` en `KLCLEUNIK` automatisch mee onder `extra_fields` wanneer deze PROJ-kolommen in de gemelde metadata aanwezig zijn, ook als ze niet als extra kolom zijn aangevinkt. Ontbrekende kolommen worden niet geraden. Voor nieuwe waarden is een geslaagde sync nodig. Bij een update moeten zowel de readerimage als het losse `sync.py`-script vervangen zijn: alleen `plenion.sh install` bouwt enkel de image. De middleware toont de gemelde versie wanneer de selectie nog niet kan worden opgeslagen.

## Unieke status-ID’s (reader 3.7)

De reader meldt nu naast code en label de `WERK.WECLEUNIK` als `id`. Middleware selecteert afzonderlijke status-ID’s en bewaart deze als `statusIds`; de SQL filtert direct op `PROJ.STAT`, voor kinderen op `M.STAT` van het hoofdproject. Gelijke codes worden niet meer samengevoegd. Status-ID’s zijn uniek binnen de database van een bedrijf. Een selectie mag niet tegelijk status-ID’s en oude codes bevatten.

Bestaande codefilters blijven werken. Zodra reader 3.7 de ID-lijst heeft gemeld, zet de middleware bij opnieuw opslaan de geselecteerde codes om naar de bijbehorende ID’s (alle ID’s bij een gedeelde code). Onbekende codes blijven zichtbaar voor expliciete correctie. Oudere readers mogen geen ID-filter ophalen of opslaan. Werk Portal API/web bij, installeer de volledige reader 3.7, voer `sudo ./plenion.sh statuses` en daarna `sudo ./plenion.sh sync` uit en sla de gewenste middlewareselectie opnieuw op. Een volgende sync past deze selectie toe.

Portal bewaart de ontvangen verplichte status-ID ook als `sourceExtraFields.STAT`. De statuskeuze in Projecten gebruikt deze ID samen met het bedrijf. Bij een specifieke statuskeuze wordt de standaardfase ‘In uitvoering’ opgeheven, zodat ook bijvoorbeeld status 02 getoond kan worden. Bestaande projecten krijgen de ID bij de volgende import. Alleen hoofdprojecten uit de bestaande dossierselectie komen in dit overzicht; status 02 uitsluitend op een gekoppelde offerte wijzigt de status van het hoofdproject niet.

