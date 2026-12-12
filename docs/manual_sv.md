# Kort handbok för planerare och handläggare

Den här handboken är för nätbolagets planerare och handläggare. Den beskriver vad varje vy i
Kapacitet+ är till för, hur en ansökan går från mottagen till beslutad, hur kapaciteten
publiceras, och var nätbolagets inställningar och bevis finns.

> **Om språket.** Ingen med svenska som modersmål har granskat den här texten än. Den följer
> termerna i [glossary.md](glossary.md), samma termer som gränssnittet använder. Hör av er om ett
> ord låter fel.

Handboken innehåller inga siffror från beräkningarna. Den säger var en siffra finns, inte vad den
är: siffrorna står i vyerna och i filerna som kommandona skriver. Gränssnittet märker vilka data
som är verkliga och vilka som är syntetiska; förklaringen står i statusraden.

Kommandona skrivs här som `kapacitet …`. Samma kommando fungerar som `python -m kapacitet …`.
`kapacitet <kommando> --help` visar alla val.

## Innan du börjar: inloggning och roller

En installation för ett nätbolag kräver oftast inloggning. Du loggar in med organisationens konto
hos er identitetsleverantör. Kapacitet+ ser aldrig ditt lösenord. Det sparar ditt användar-id,
ditt namn och din roll med varje beslut och varje sigill du gör.

Rollen tilldelas hos identitetsleverantören, inte i Kapacitet+. Det finns fyra roller:

| Roll | Får |
|---|---|
| planerare | bedöma anslutningar, kontrollera ett näts filer, registrera ansökningar, kontrollera en elmätare |
| beslutsfattare | allt som en planerare får, och dessutom godkänna och avslå, tömma kön, ändra nätbolagets inställningar, signera regeln, utfärda scheman och registrera marknadsbaserade alternativ |
| administratör | allt som en planerare får, och dessutom ändra inställningarna, signera regeln, utfärda scheman, registrera marknadsbaserade alternativ, och importera och byta nät |
| granskare | läsa allt och ladda ner underlaget till Ei; ändrar ingenting |

Bara beslutsfattaren godkänner och avslår. Den som sköter installationen beslutar alltså inte om
ansökningar, om inte samma person har båda rollerna. En knapp som kräver en annan roll är grå och
säger vilken roll som behövs. Är du inloggad utan roll säger sidan det; be då administratören om
en roll.

Utan inloggning (en demo eller en lokal kopia) får alla göra allt. Hur inloggningen slås på står i
[sso.md](sso.md).

## Startfönstret och projekten

Starta servern med `kapacitet serve` och öppna adressen den skriver ut. Först visas
**startfönstret**: projekten på servern i en tabell, det valda projektets uppgifter och knappen
*Öppna projekt*. Ett projekt är ett lågspänningsnät med sina studier. Det projekt som servern
redan står på öppnas direkt. Ett annat projekt kräver att servern startar om i projektets mapp:
fönstret frågar först och går in i projektet när servern är tillbaka. Bedömningar, kö och
ansökningar hör till varje projekt och stannar där.

*Nytt projekt…* skapar ett projekt i tre steg (källa, kontroll, bygge) från en nätexport med fyra
CSV-tabeller, från ett exempelnät eller från en projektfil; det kräver rollen administratör. Ett
exempelnät är syntetiskt och märks så i projektlistan, i statusraden och på utskrifterna.
*Exportera (.zip)* skriver ett projekt som en projektfil: dess tabeller och vad det är, utan
resultat, som beräknas på nytt där filen öppnas.

Bland exempelnäten finns också ett mellanspänningsnät: pandapowers CIGRE-referensnät, en 20 kV-ledning
bakom en transformator på 25 MVA. Det blir ett eget projekt, märkt *Mellanspänning*, med gränserna för
en mellanspänningsstudie i projektets `study.toml` (exemplets platshållare, som nätbolagets egna
ersätter). Dess vyer är *Kapacitet*, med vad varje 20 kV-nod klarar av ny produktion och ny last varje
timme i väderserien, och *Anslutningsansökan*, där en ny anslutningspunkt bedöms i megawatt (även ett
batteri, med jämn export) med de timmar en anslutning med villkor skulle hållas tillbaka varje väderår.
Ett nätbolags eget mellanspänningsnät kommer in genom samma kontrakt: en transformator med 1 kV eller
mer på sekundärsidan gör exporten till ett mellanspänningsnät, där customers.csv listar
anslutningspunkterna med sin `peak_kw` (ingen säkring), och den byggs som ett mellanspänningsprojekt.
Nätet är då nätbolagets; varje punkts timlast är de syntetiska hushållens profil skalad till dess
toppeffekt, vilket står på skärmen.

Startfönstret har två flikar, *Projekt* och *Studier av många stationer*. Kolumnen *Tim över
statisk* i projekttabellen säger hur mycket mer solel timstudien ansluter än den statiska studien,
som median och spann över anslutningsordningarna.

Kabelnamn som programmet inte känner till stoppar kontrollen, med namnet och antalet sträckor. I
steg 2 översätter du varje namn till en typ i katalogen över svenska kablar
(`config/cable_types_se.toml`, där varje typ har sin tillverkares datablad), och översättningen sparas
som projektets `cable_types.csv`. Exporten kan också ha med en egen `cable_types.csv`, som översätter
namnen till katalogtyper eller till egna data.

I sista steget anger du var nätet ligger: läget (transformatorns, om exporten har det, eller
inskrivet) och elområdet, som du väljer själv; inget gissar det. Bygget hämtar då den platsens
solinstrålning från SMHI STRÅNG, temperaturen från den närmaste SMHI-stationen som har alla väderår
och elområdets priser, och projektets kort säger varifrån väder, priser och hushåll kommer. Utan
läge används referensplatsens väder och priser, och det sägs. Koordinater i SWEREF 99 TM räknas om
till grader.

Har exporten säkringarna i ledningarnas början (kolumnen `fuse_a` i `lines.csv`) används de, och
studierna håller varje sådan sträcka till sin säkring. För ett nät som programmet själv har byggt
dimensionerar `kapacitet design` säkringen i varje lednings början: den största säkringen som skyddar
huvudkabeln och löser ut inom frånkopplingstiden vid ett fel längst ut. Räcker den inte för
ledningens högsta last får ledningen nästa kabeltyp i `main_cable_upgrade_types`, och skyddsvyn säger
vilka ledningar som ändrades. Ett importerat nät behåller nätbolagets egna kablar och säkringar.

Bygget beräknar först projektets kapacitet: acceptansgränsen med den statiska studien och med
timstudien, förbrukningskapaciteten, utgångsläget för en ansökan och kontrollerna. Projektet går att
öppna så snart den delen är klar. Är de dynamiska gränserna påslagna erbjuder startfönstret sedan
*Beräkna studierna med dynamiska gränser*, ett andra bygge av samma projekt. Det startar bara för ett
projekt som inte används, och om det misslyckas går projektet fortfarande att öppna.

Inne i ett projekt ramas vyn in av fyra delar:

- **Menyraden** överst: Arkiv, Visa, Studie, Resultat, Verktyg och Hjälp. Varje vy finns i en meny
  med sin siffertangent. *Studie › Beräkningsstatus…* visar vad som är beräknat för projektet,
  när, och med vilket kommando varje del beräknas på nytt. De tunga studierna körs från
  kommandoraden, inte från webbläsaren.
- **Projektträdet** till vänster: nätet (kartan, transformatorn, de utgående ledningarna och husen
  på var och en), studierna, resultaten och referensen. En studie öppnar sin vy, och ett hus väljs
  i alla vyer. T fäller ihop trädet till en rad med ikoner.
- **Nätet ritas på två sätt.** Där en vy ritar nätet (grannskapet, anslutningsansökan och
  kapacitetsvyn) växlar *Karta | Schema* uppe till höger mellan nätet på kartan och nätet som
  enlinjeschema: transformatorn över lågspänningsskenan, varje utgående ledning under den, varje
  kabelskåp som en skena med sina utgående grupper och varje hus på sin servisledning. Schemat ritas
  automatiskt från nätets egna tabeller och har kartans färger, samma valda hus och samma kort
  under pekaren. Närmare visas husnumren, och sedan varje kabels typ och längd och namnet på den
  nod den når. *Visa › Nätet som* och tangenten V gör samma sak, och valet sparas.
- **Varje utgående ledning har sin färg.** På kartan och i schemat har kablarna och kabelskåpen sin
  utgående lednings färg, med beteckningen (L1, L2…) vid ledningens början; husen behåller färgen för
  det vyn visar om dem. Kartan visas i plan, ovanifrån, på en stadskarta med skalstock, med husen
  platta och nätstationen märkt med sin transformator; *Plan | 3D* (eller *Visa › Kartans vinkel*)
  lutar den och reser husen. I schemat ritas varje kund som en last, en pil under sin servisledning.
  I grannskapet färgar *Färglägg kablar efter: Belastning* kablarna efter timmens belastning i
  stället, och kartnyckeln är hopfälld tills den öppnas.
- **Nätet kan ändras i sitt schema.** *Arkiv › Redigera nätet…* öppnar nätredigeraren med det öppna
  projektets nät. Klicka på en skena, en kabel, en kund eller transformatorn i enlinjeschemat och ange
  dess data bredvid; lägg till ett kabelskåp, en utgående ledning eller en kund på en servisledning
  från den valda noden, infoga ett kabelskåp i en kabel, eller ta bort en nod med allt bortom den.
  Varje ändring kan ångras (Ctrl+Z). *Arkiv › Rita ett nytt nät…* börjar i stället från en
  transformator med sin skena. Redigeraren beräknar ingenting och ändrar aldrig det öppna projektet:
  *Spara som nytt projekt…* lämnar nätet till samma steg som en export (kontrollen, platsen och
  bygget), så en variant blir ett eget projekt som kan jämföras med det ursprungliga. En nod som
  läggs till i redigeraren saknar koordinater: kartan ritar den inte, men schemat gör det.
- **Utdatafönstret** nederst: vad programmet har gjort för dig, med klockslag: en bedömning och
  dess steg, ett projekt som öppnas eller byggs, en fil som förseglas. Det är stängt tills du
  öppnar det med O eller med sista raden i statusraden.
- **Statusraden**: om servern svarar, en körning som pågår och vilket steg den är på, projektet och
  referensåret, vilka data som är verkliga och vilka som är syntetiska, språk och tangenter.

## Vyerna

Tangenten 0 går till startfönstret och siffertangenterna väljer en vy, i den ordning vyerna visas. Ctrl + K söker vyer,
adresser och det menyerna gör, och ? visar alla tangenter. Adressfältet
beskriver det du tittar på, så en länk visar samma sak för den som får den.

| Vy | Till för |
|---|---|
| **Sverige** (`national`) | Bakgrunden: produktion och förbrukning per elområde, och varför nätkapaciteten är flaskhalsen. |
| **Området** | Nätstationen och husen timme för timme. Årsremsan väljer timme; scenariot väljer statisk gräns eller timstudie, och med dynamiska gränser påslagna även utan styrning och med dynamiska gränser. Tabellen över husen går att söka och sortera. |
| **Kapacitet** | Acceptansgränsen och förbrukningskapaciteten med den statiska studien och med timstudien, nätet på kartan i 3D, verifieringen timme för timme och känsligheten. Med dynamiska gränser påslagna heter vyn *Statisk mot dynamisk* och visar också när gränserna begränsar, fördelningsreglerna, värdet och jämförelsen med förstärkning. |
| **Anslutningsansökan** | Bedöm en anslutning för ett hus: solceller, elbilsladdare, värmepump, och batteri med dynamiska gränser påslagna. Här registrerar ni en ansökan som kommit via er egen kanal, och här beslutar ni om den. |
| **Drift** (`envelopes` eller `portal`) | Inkorgen med ansökningar, ett hus schema för en dag, marknaden först, sommaren i skuggdrift och mätarkontrollen. Med bara portalen påslagen heter vyn *Ansökningar* och innehåller inkorgen och inställningarna för regeln och portalen. |
| **Årsrapport** (`envelopes`) | Det som nätbolaget lämnar in till Ei: nedregleringen som sista utväg, avtalen, underlaget till Ei, icke-marknadsbaserad omdirigering och uppgifterna om ett hus. |
| **Scenarier 2030** (`scenarios`) | Hur långt området kan elektrifieras med solceller, elbilar och värmepumpar innan någon metod kräver förstärkning. |
| **Metod & data** | Datakällorna och deras licenser, modellens indata med källa, valideringen, skydden, kontrollen av ert eget nät (Ditt nät), begränsningarna och, med dynamiska gränser påslagna, prognosen. |

**Vilka vyer som visas.** Som standard visar en installation fyra vyer: Området, Kapacitet,
Anslutningsansökan och Metod & data. Fyra delar finns kvar i programmet och slås på av den som
driver installationen, med `KAPACITET_FEATURES`: de dynamiska exportgränserna (`envelopes`, en
experimentell modul), Sverige (`national`), Scenarier 2030 (`scenarios`) och sökandeportalen
(`portal`). En del som inte är påslagen syns inte i någon meny, i projektträdet eller i sökningen,
och en länk dit öppnar Kapacitet.

**Sökandeportalen** (`#/apply`) är en egen sida för hushållen, inte för nätbolaget. Hushållet väljer
sin adress, anger vad det vill ansluta, läser svaret och ansöker. Portalen frågar inte efter namn,
e-post eller personnummer. Hushållet får en referenskod, och det är bara med den som ansökan går
att följa. Portalen visar ert namn, er logotyp och er kontakt (se Inställningarna nedan). Länken
*Öppna sökandeportalen* finns i Drift, under Ansökningar.

## Kriterier, körning och studiefall

**Studiens kriterier** (*Studie > Studiens kriterier…*, eller länken under siffrorna i Kapacitet) är
det som båda studierna beräknas med. Den statiska metoden är nätbolagets egen och ändras här:
solelens andel av märkeffekten i sommarbilden, hushållslasten då, den största spänningshöjningen i en
anslutningspunkt och den högsta belastningen. De två sista gäller både den statiska studien och
timstudien. Skriv i fältet *Angiven av* var metoden kommer ifrån. En ändring gäller från nästa
körning.

Under **Nätbolagets val för studien** finns det som en planerare annars antar för hand. Alla är
avslagna som standard utom spänningsmarginalen, som mäts i varje punkt:

- **ledartemperaturen** som kablarnas resistans räknas vid (20 °C som standard);
- **effektfaktorn** som nätbolaget kräver av nya växelriktare, när de tar upp reaktiv effekt;
- **kortvarig överlast** av transformatorn och av kablarna: hur många timmar per år och upp till hur
  många procent;
- **spänningsmarginalen** under den undre gränsen: uppmätt punkt för punkt från hushållens last inom
  timmen (standard), eller fast, densamma överallt;
- **förbrukningsregeln** i den statiska studien: Velander med nätbolagets egna konstanter (utan
  standardvärde), samtidighet för laddarna och en lägsta hushållslast.

Båda studierna och varje kontroll av en ansökan följer valen. Med en effektfaktor under 1 beräknas
inte de dynamiska gränserna. Kapacitet säger under siffrorna vilka val som gäller, och regionen
**Utan att bygga** visar vad ett val ger på det här nätet: timstudien med och utan växelriktare som
tar upp reaktiv effekt och med kortvarig överlast, och laddarna som får plats med timrar som startar
bilarna på natten mot laddning vid ankomst. Siffrorna kommer ur känsligheten och
förbrukningsstudien, med det tecken de har: ett val kan också ta kapacitet. Att ta upp reaktiv
effekt sänker spänningshöjningen men ökar strömmen i transformatorn och kablarna.

**Kör** (*Studie > Kör…*) beräknar projektets kapacitet på nytt med kriterierna som de står. Välj
underlag: alla väderår, som ger siffrorna att publicera och kan ta timmar, eller en snabb körning
med ett väderår, för att pröva en ändring. En snabb körning ersätter projektets resultat, så
siffrorna gäller sedan ett år. Körningen går i en egen process: fönstret visar vilket steg den är
på, hur länge den har gått och ungefär hur långt det är kvar, och statusraden visar detsamma när
fönstret är stängt. Den kan stoppas. En körning som stoppas eller misslyckas lämnar några resultat
nya och resten gamla, och fönstret säger det tills en körning har gått klart.

**Studiefall** (*Resultat > Studiefall…*) listar varje beräkning av projektet: när den gjordes, de
tre huvudsiffrorna, vad den beräknades med och dess rapport.

**Kapacitetsrapporten** sparas med varje beräkning, som PDF på svenska och engelska. Den har ett
nummer på varje sida, `KAP-<beräkningens datum>-<åtta tecken ur indatans fingeravtryck>`, och
innehåller nätet, kriterierna med deras grund, kapaciteten per anslutningsordning, transformatorns
år, de utgående ledningarna, de mest belastade sträckorna, förbrukningskapaciteten och känsligheten.
*Arkiv > Exportera rapport (.pdf)* hämtar den, och `kapacitet report --format pdf` skriver den från
kommandoraden. Rapporten är ett utkast tills en person har skrivit under den.

Rapporterna ligger också i projektträdet, under *Rapporter*. I *Studiefall* förseglar *Försegla
rapporten* en sparad rapport i beviskedjan med rapportens kontrollsumma, vem som gjorde det och när.
Har installationen en nyckel för att signera rapporter signeras dessutom varje PDF-fil inuti, och
*Signerad PDF* hämtar den: en PDF-läsare visar då signaturen och kontrollerar att filen är oförändrad.
Signaturen är en PAdES-grundsignatur enligt ETSI EN 319 142-1, nivå B-B, och nivå B-T med en
tidsstämpel inuti där `KAPACITET_TSA_URL` anger en tidsstämplingstjänst. Nivå B-LT nås där också
certifikatens spärrstatus kan hämtas: filen innehåller då certifikaten och deras spärrstatus, så att
signaturen kan kontrolleras långt senare. *Studiefall* visar nivån för varje signerad fil.
Nyckeln och certifikatet är nätbolagets egna (`KAPACITET_REPORT_SIGN_KEY` och
`KAPACITET_REPORT_SIGN_CERT`), eller ett självsignerat par som `kapacitet seals report-cert --name
"<nätbolaget>"` skapar; med ett självsignerat certifikat visar läsaren undertecknaren som inte betrodd.
Har nätbolaget angett sitt namn och sin logotyp i inställningarna står de i rapportens sidhuvud.
PDF-filen är PDF/A-2b: valideringsverktyget veraPDF godkänner alla slags rapporter, även en signerad
och en med nätbolagets sidhuvud. Vilken del av PDF/A nätbolagets arkiv kräver får bekräftas med det.

**Nätbolagets senaste beslut** (*Resultat > Nätbolagets senaste beslut…*) jämför programmet med
er egen praxis. Lämna över en CSV med de anslutningsärenden ni har beslutat om på senare tid: kunden
(`customer_id` eller `cid`), vad som söktes (`pv_kwp`, `pv_kw_ac`, `ev_kw`, `heat_pump`, `fuse_a`), ert
beslut (`decision`: beviljad, avslag eller villkor) och gärna datumet (`decided_on`). Varje ärende bedöms som programmet bedömer en
ansökan i dag, och tabellen visar var de två möts och var de skiljer sig, särskilt de ärenden ni
avslog eller villkorade som timstudien hade anslutit fast. Jämförelsen sparas med projektet, kan
hämtas som CSV och står i kapacitetsrapporten.

## En ny anslutningspunkt

*Studie > Ny anslutningspunkt…* (eller knappen i **Anslutningsansökan**) bedömer en anslutning som
inte finns i nätet än: ett hus på en tom tomt, ett garage, en laddplats eller en liten solpark på en
ny servisledning från ett kabelskåp eller från nätstationens skena. Ange var den ansluts,
servisledningens längd och typ, huvudsäkringen och vad som ska anslutas. Svaret ger:

- den största produktion och den största förbrukning som varje timme i väderåren klarar, i båda
  ändarna av mellanspänningsbandet, och vad den statiska studien säger;
- för det som är större: hur många timmar och hur mycket energi en anslutning med villkor skulle
  begränsas varje väderår, med medianåret och spannet. Det är svaret som den som ansluter behöver
  innan ett avtal skrivs;
- om huvudsäkringen bär det som ska anslutas.

Bedömningen räknar mot den publicerade nätsituationen, eller mot kön med dess godkända ansökningar
om du väljer den. Den förseglas inte och ändrar ingenting i nätet.

## Dagens ansökningar

### 1. Ansökan kommer in

En ansökan kommer på ett av två sätt:

- **Via portalen.** Hushållet bedömer och ansöker själv. Ansökan hamnar i inkorgen.
- **Via er egen kanal** (telefon, e-post, ett ärendesystem). Öppna **Anslutningsansökan**, välj huset
  på kartan eller sök adressen, ange vad det gäller och tryck *Bedöm anslutningen*. Under svaret
  trycker du *Ansök* i blocket *Ansök om den här anslutningen*. Ansökan får en referenskod och
  hamnar i samma inkorg.

Formuläret följer en föranmälan: **huvudsäkringen** som begärs (lämna husets egen, eller välj ett
annat säkringsabonnemang), **produktionen** (panelernas kWp, växelriktarens märkeffekt om den är en
annan än panelerna ger, och dess faser) och **förbrukningen** (laddarens effekt och faser,
värmepump). En säkringshöjning bedöms på två sätt: det som ansökan anger bedöms med den nya
säkringen, och svaret säger dessutom om anslutningspunkten klarar hela den nya rätten, enligt
timstudien och enligt den statiska vinterbilden. Är husets säkring för liten för det som begärs
erbjuder svaret samma ansökan med den säkring som behövs.

**Nätsituationen.** Kom nätet med sina anläggningsuppgifter (`equipment.csv`) öppnar formuläret på
*Som anslutet i dag*: solelen som finns enligt uppgifterna, och ingen tillagd. Det är också vad en
ansökan via portalen möter. Situationen *Statisk gräns nådd* är en planeringssituation, inte dagens
nät: alla solcellsanläggningar som den statiska studien tillåter är anslutna; ett nät utan
anläggningsuppgifter har bara den. Har kön godkända ansökningar bedöms nästa ansökan mot nätet med
dem.

Referenskoden visas en gång, för den som ansöker. Inkorgen visar bara dess början. Skriv aldrig
personuppgifter i en motivering eller anteckning: den förseglas och sparas som bevis.

### 2. Bedömningen

Inkorgen finns i **Drift**, under **Ansökningar**. En ansökan bygger på en sparad bedömning. Har kön
ändrats sedan dess bedöms ansökan på nytt mot nätet som det ser ut nu. Därefter ger nätbolagets
regel sitt förslag:

- **fast anslutning** när den statiska studien godtar allt och husets huvudsäkring och faser klarar det;
- **med dynamisk exportgräns** när exportgränsen håller nedregleringen och den oförsörjda laddningen
  inom nätbolagets trösklar, och ingen gräns i nätet överskrids;
- **till en handläggare** i alla andra fall, med skälen.

Utan dynamiska gränser finns ingen exportgräns att ansluta med. Då föreslår regeln **fast anslutning
enligt timstudien** när ingen timme av något väderår bryter en gräns med allt som ansökan begär, och
annars går ansökan till en handläggare med de timmar då en gräns skulle överskridas.

Regeln avslår aldrig. Ett avslag är alltid en persons beslut.

### 3. Beslutet: rådgivande läge och den signerade regeln

Från början står regeln i **rådgivande läge**. Den föreslår bara, och en handläggare avgör varje
ansökan.

Nätbolaget kan slå på **Automatiska beslut**. Regeln beslutar då själv, men bara det som en person
har signerat. Tryck *Signera regeln…* i blocket *Nätbolagets regel* och fyll i ditt namn, din roll,
vilka slags ansökningar den får avgöra, den största solcellsanläggningen och sista giltighetsdag.
Signaturen förseglas. En ansökan utanför signaturen, under andra trösklar eller efter
giltighetsdagen går till en handläggare. Ett beslut av regeln är märkt *beslutad av regeln* och
sparar signaturens kontrollsumma. För en studie signeras regeln med
`kapacitet study sign-rule <studie> --by "namn, roll" --kinds pv,ev --max-pv-kwp <kWp> --valid-until <datum>`.

En ansökan som väntar på en handläggare avgörs med *Besluta* i inkorgen. Valen är *Anslut fast*,
*Anslut med den här exportgränsen* och *Avslå*, med en motivering. Utan dynamiska gränser är valen
*Anslut fast* (när den statiska studien godtar ansökan) eller *Fast anslutning enligt timstudien*,
och *Avslå*. *Utvärdera igen* skickar
tillbaka ansökan för en ny bedömning. Adressen i inkorgen öppnar bedömningen i
**Anslutningsansökan**, där samma beslut finns i blocket *Beslut*.

Överst i inkorgen står nyckeltalen: mottagna ansökningar, andelen som regeln beslutade, mediantiden
till beslut och den anslutna solelen. Siffrorna räknas från inkorgens egna händelser.

### 4. Kön, och varför ett godkännande kontrollerar varje väderår

Ett godkänt hus går in i **kön**. Nästa ansökan bedöms mot nätet med det huset inräknat: först till
kvarn, och ett godkänt hus behåller sin exportgräns.

Svaret som du ser när du bedömer en ansökan räknas för referensåret. När ansökan godkänns
kontrolleras den på nytt för **varje väderår** med fullständig lastflödesberäkning, och nätets
tillstånd räknas om för varje år med huset inräknat. Ett år med annat väder kan ge andra timmar vid
gränsen. Kontrollen ser till att kön aldrig tar nätet över dess gränser, oavsett väderår. Därför tar
ett godkännande längre tid än en bedömning; vyn visar hur långt den har kommit.

En bedömning som gjordes mot en äldre version av kön kan inte godkännas. Vyn säger då *Kön har
ändrats sedan det här svaret*; bedöm ansökan på nytt. Godkänner regeln en ansökan går den samma
väg som ett beslut av en person.

*Töm kön* tar bort alla beslut ur kön, och nästa ansökan bedöms mot det publicerade nätet igen.
Besluten finns kvar i beviskedjan, och *Beslutslogg (CSV)* listar alla beslut som någonsin
förseglats.

## Publiceringen per kvartal eller månad

En studie täcker många nätstationer och ligger i en egen mapp utanför Kapacitet+:s egna filer.
Startfönstret listar studierna i studiernas mapp, och *Ny studie…* skapar demonstrationen (tre
syntetiska nätstationer), en tom studie eller en från kontraktsmappar (en .zip med en mapp per
nätstation) eller från CGMES-filer med kundernas tabell. Studiens vy bygger nätstationerna, så många
samtidigt som det lediga minnet räcker till, visar varje nätstations läge, kapacitet, begränsning och
marginal, och tar en körning genom insamling, granskning, signatur, publicering och jämförelse, med
körningens filer att ladda ner. Appen kör samma kod som kommandona nedan.

Välj en nätstation i tabellen och tryck *Öppna som projekt* för att arbeta med den som ett eget
projekt: dess karta, dess utgående ledningar, varje hus och anslutningsansökningar. Första gången
sparas nätet som projekt och kapaciteten beräknas där; därefter leder knappen till samma projekt.
Studiens egna värden ändras inte.

Mätaravläsningar läggs till från studiens vy (*Lägg till mätaravläsningar…*) eller från ett projekts
kort, och kontrolleras direkt. Läsaren tar långt format med UTC-förskjutning, svensk lokal tid utan
förskjutning (timmen som klockan visar två gånger i oktober tas i mätarens ordning, sommartid först),
Wh och en rad per mätare och dag med 24 eller 96 kolumner. Nästa bygge använder dem.

**Nätbolagets statiska metod.** Under Metod & data anger du den statiska studie som nätbolaget redan
använder: solcellernas effekt i sommarens ögonblicksbild, hushållslasten då (lägsta last dagtid,
ingen last eller en fast last per kund) och nätbolagets egna gränser för spänningshöjning i
anslutningspunkten och för belastning. Standardprofilen är dagens statiska studie. De statiska
siffrorna ändras när kapaciteten beräknas igen; vyn visar kommandot. En studie anger samma värden i
`study.toml` under `[assumptions]`, och nätbolagets egna statiska resultat per kund läggs till från
studiens vy och jämförs vid valideringen.

**Rapporten.** *Arkiv › Exportera rapport (.docx)* laddar ner projektets kapacitetsrapport på svenska:
indata och deras kvalitet, metoden och kriterierna, den statiska studien och timstudien för produktion
och förbrukning, valideringen och versionen. En studies körning har sin rapport bredvid körningens
filer. Samma rapport från kommandoraden: `kapacitet report`, och för en körning
`kapacitet report --study <studie> --run <körning>`.
En körning är ett kvartal (skrivet som `ÅÅÅÅQn`) eller en månad (`ÅÅÅÅ-MM`). Med
`cadence = "monthly"` under `[publication]` i `study.toml` blir månaden standard när `--run`
utelämnas. Studiens indata beskrivs i [study-inputs.md](study-inputs.md).

Kommandona i ordning:

```bash
kapacitet study fetch <studie>        # väder och spotpriser
kapacitet study import <studie>       # en mapp per nätstation från nätexporten
kapacitet study check <studie>        # datakvaliteten för varje nätstation
kapacitet study build <studie>        # bygger de nätstationer vars indata ändrats
kapacitet study status <studie>       # vad varje nätstation är och hur bygget gick
kapacitet study collect <studie> --run <körning>   # alla nätstationers kapacitet
kapacitet study validate <studie>     # modellen mot mätningarna
kapacitet study review <studie> --run <körning>    # granskningslistan
kapacitet study sign <studie> --run <körning> --by "namn, roll"
kapacitet study publish <studie> --run <körning>
kapacitet study diff <studie> --to <körning>       # vad som ändrats sedan förra körningen, och varför
```

**Granskningen.** `study review` skriver `runs/<körning>/review.csv`. Nätstationen med minst
marginal står först, med det som bör kontrolleras. Vill du rätta en siffra skriver du det i
`runs/<körning>/corrections.csv`, med kolumnerna `station_id`, `field`, `value`, `reason` och `by`.
En rättelse kan bara göra publiceringen försiktigare: sänka `generation_kw` eller `consumption_kw`,
dölja en nätstation (`hidden`) eller lägga till en anmärkning (`note`). Den skriver aldrig över det
beräknade värdet; publiceringen visar båda. En rättelse som inte kan gälla (utan skäl, med ett högre
värde, en okänd nätstation) listas som ett fynd och tillämpas inte. Kör `study review` igen efter en
ändring.

**Signaturen.** `study sign` förseglar varje utdatafil i studiens egen beviskedja. Ändras något
efter signaturen blir publiceringen ett utkast igen tills någon signerar på nytt.

**Publiceringen.** `study publish` skriver `runs/<körning>/publication/`: kapaciteten som CSV och
GeoJSON, beräkningsgrunderna, valideringsrapporten, manifestet och kartan för inbäddning (`embed/`).
Är körningen inte signerad, eller har den ändrats efter signaturen, står det UTKAST på varje fil.
`disclosure_report.csv`, som säger vilken nätstation som ligger i vilken cell, stannar bredvid
mappen och publiceras aldrig.

**Avrundning.** Varje publicerat värde avrundas nedåt till närmaste 5 kW (`[disclosure] precision_kw`):
beräkningen är inte noggrannare än så, och ett värde med decimaler lovar mer än den håller.

**Små celler.** I en cell med färre än 20 kunder avrundas varje värde nedåt till närmaste 10 kW
(`[disclosure] round_kw` och `round_below_customers` i `study.toml`). Det gör skillnaden mellan två
publiceringar grövre, men tar inte bort den: sjunker värdet i en liten cell har något anslutits där.
Värdena 10 kW och 20 kunder är programmets förval, inte en sekretessbedömning av ert nät.

**Delad kapacitet längre upp.** Sätts ett värde av en nivå längre upp i nätet (`upstream.csv`)
anger kolumnerna `generation_shared_by_stations` och `consumption_shared_by_stations` hur många
nätstationer som delar på den kapaciteten. Värdena för de stationerna är samma kapacitet och får
inte summeras.

**Validering mot mätningar.** `study validate` jämför modellen med era mätningar men avgör
ingenting. Vad som är godkänt bestämmer ni själva i `[validation]` i `study.toml`: största
avvikelse för kundspänningen och för transformatorns belastning (95:e percentilen) och minsta andel
kunder med mätvärden, med källa. Utan sådana kriterier redovisas ingen nätstation som validerad.
Med dem publiceras en nätstation som ligger utanför inte alls: cellen saknar värde och fyndet
anger varför.

**Kartan på er webbplats.** Kopiera hela mappen `publication/` till webbplatsen och bädda in
`embed/index.html` i en iframe. Kartan behöver inget bibliotek och hämtar inget utanför sin mapp,
om inte studien anger en bakgrundskarta.

**Publiceringens API.** Servern kan också lämna ut de signerade publiceringarna själv. Det är
avstängt från början; administratören slår på det med `KAPACITET_PUBLICATIONS=1` och
`KAPACITET_STUDY_DIR` och startar om servern. Bara en signerad publicering lämnas ut; ett utkast
lämnas aldrig ut. Detaljerna, och hur kartan bäddas in, står i [publication.md](publication.md).

**Ärenden i grupp.** `kapacitet study cases <studie> <fil.csv>` kontrollerar en grupp ansökningar
nätstation för nätstation och skriver förslagen och de svenska bilagorna.
`kapacitet study sync <studie> --approved <fil.csv>` bygger om varje nätstations kö från era
godkända anslutningar.

## Drift

**Drift** visar det som nätbolaget utfärdar för husen med villkorat avtal. Allt här är
utfärdat dagen före; perfekt framförhållning är en planeringssiffra och utfärdas aldrig.

**En dag.** Välj ett hus och ett datum. Vyn visar husets schema: en exportgräns per intervall
(en kvart som standard), bredvid den export huset skulle ha utan gränserna. *Utfärda filen (XML)*
laddar ner filen för växelriktaren, och utfärdandet förseglas. *Gräns utan schema (XML)* är gränsen
som gäller när inget schema når fram. Har huset en elbilsladdare med importgräns finns också
*Laddprofil (OCPP 1.6J)*. Filerna är modellerade efter standarderna men inte certifierade.

Under laddprofilen visar blocket **Importgränser för elbilsladdare** fönstret som importgränserna
utfärdades med, bredvid fönstret i inställningarna, och hur ofta husen gick över sitt planeringstak.
Skiljer sig fönstren åt nekas laddprofilen tills importgränserna utfärdas igen; blocket visar
kommandot, `kapacitet compute --stage extra --only operation`. Fönstret ändras i samma block.

**Marknaden först.** En dag utfärdas först efter resultatet från dagen före-marknaden, vid den tid
som blocket anger. Måste en dag utfärdas tidigare skriver du skälet; skälet förseglas med
utfärdandet. Innan ett avtal tecknas, och innan en period med gränser, registrerar nätbolaget vilka
marknadsbaserade alternativ det har undersökt: *Registrera en undersökning*, fyll i alternativen och
resultatet, och *Registrera och försegla*. En dag som ingen sådan post täcker får en varning i sin
post när den utfärdas.

**Sommaren i skuggdrift.** Gränserna utfärdas varje dag under säsongen som om de gällde, med årets
verkliga väder, och bedöms med de två prov som ett pilotprojekt måste klara innan det tas i drift.
Vyn säger om proven är klarade. Välj en dag i tabellen för att öppna dess schema.

**En elmätare.** Ladda upp ett hus mätvärden som CSV, eller prova den syntetiska dagen. Vyn jämför
varje mätvärde med gränsen för dess intervall och listar överträdelserna. Filformatet står under
knappen. För alla avtal i en studie samtidigt: `kapacitet meter-compliance --study <studie>`.

## Årsrapporten och underlaget till Ei

**Årsrapport** visar det som nätbolaget lämnar in till Ei för sina villkorade avtal. Överst väljer
du underlag: *Utfärdad dagen före* (det som faktiskt kan utfärdas) eller *Perfekt framförhållning*.
*Fördelningsregel* visar rapporten med en annan regel; *Gör den till nätbolagets regel* byter regel.

- **Sista utväg**: varje nedreglerad timme, och vilken del av nätet som annars hade överskridit sitt
  märkvärde.
- **Avtal**: varje villkorat avtal med årets nedreglering.
- **Till Ei**: varje villkor i Ei2025:01 bredvid det som modellen visar om det. Under *Det som bara
  nätbolaget kan intyga* skriver nätbolaget sina egna intyg; appen intygar dem aldrig åt er.
  *Ladda ner underlaget (förseglat)* laddar ner paketet och förseglar vad som laddades ner.
- **Omdirigering**: den årliga rapporten om icke-marknadsbaserad omdirigering (EU 2019/943,
  artikel 13.4), alltid på underlaget utfärdat dagen före.
- **Ett hus**: det som en kund kan läsa om sin egen anslutning, med varje nedreglerad timme.

Allt detta är **underlag, aldrig en juridisk bedömning**. Om ett villkor är uppfyllt avgör Ei.

Samma underlag finns som filer:

- `kapacitet compliance`: granskningsspåret och årsrapporten;
- `kapacitet redispatch-report`: rapporten om omdirigering;
- `kapacitet method-dossier`: metodbeskrivningen till Ei, på svenska, med varje värde ur data
  (`--study <studie>` för en studie).

## Nätbolagets inställningar

Inställningarna är nätbolagets. Varje ändring förseglas. De sparas i `data/requests/settings.json`,
eller i PostgreSQL när installationen använder en databas. Administratören och beslutsfattaren får
ändra dem.

Alla inställningar finns samlade under Drift › Inställningar, ordnade efter vad de styr: ansökningarna
och regeln, exportgränserna och avtalen, marknaden och omdirigeringen, portalen och intygen till Ei.
Där står varje inställnings värde, vad den betyder och standardvärdet när det skiljer sig, och när
inställningarna senast ändrades och med vilken roll. De som har en egen kontroll någon annanstans
visas där med en länk till den:

| Inställning | Var den ändras |
|---|---|
| Automatiska beslut, på eller av | Drift › Ansökningar, *Automatiska beslut* |
| Regelns signatur | Drift › Ansökningar, *Signera regeln…*; för en studie `kapacitet study sign-rule` |
| Portalens namn, kontakt, accentfärg och logotyp | Drift › Ansökningar, blocket *Portal* bredvid länken till portalen |
| Importgränsernas fönster | Drift › En dag, blocket *Importgränser för elbilsladdare* |
| Fördelningsregeln | Årsrapport, *Fördelningsregel* och *Gör den till nätbolagets regel* |
| Nätbolagets intyg till Ei | Årsrapport › Till Ei, *Det som bara nätbolaget kan intyga* |
| Regelns trösklar, nätet som ansökningar bedöms mot, den avtalade nivån och antalet år som förstärkningen skjuts upp | Drift › Inställningar, grupperna *Ansökningar och regeln* och *Exportgränser och avtal* |
| Tiden för resultatet från dagen före-marknaden och den utbetalda ersättningen för omdirigering | Drift › Inställningar, gruppen *Marknaden och omdirigering* |

Varje grupp sparas för sig, och bara det som ändrats skickas. En tröskel som lämnas tom följer den
avtalade nivån. Gränserna för varje fält kommer från servern. Den som inte har rätt roll ser värdena men
kan inte ändra dem.

Accentfärgen och logotypen har krav som blocket *Portal* anger. Logotypen rensas från text och
metadata innan den sparas.

**Nät.** Under Metod & data › Ditt nät kontrollerar en planerare ett näts export, och i
startfönstret gör en administratör den till ett projekt med *Nytt projekt…*. Servern byter projekt
bara när någon öppnar ett annat projekt och bekräftar, aldrig av sig själv; bedömningar, kö och
ansökningar hör till varje projekt och stannar där. Samma kontroll från kommandoraden:
`kapacitet check <mapp>`.

## Beviskedjan

Varje bedömning, beslut, tömning av kön, ansökan, ändring av inställningarna, utfärdande,
registrering av marknadsbaserade alternativ och nedladdning av underlaget **förseglas**. Posten får
en kontrollsumma (SHA-256), läggs i en kedja där varje rad bygger på den förra, och signeras med
installationens nyckel. Ändras en sparad post, eller tas en rad bort, syns det.

- *Kontrollera* under ett sparat svar kontrollerar dess sigill direkt i vyn.
- `kapacitet seals verify` kontrollerar hela kedjan: kontrollsummor, signaturer och tidsstämplar.
  En studie har en egen kedja i `<studie>/evidence`.
- **Tidsstämplar.** Med `KAPACITET_TSA_URL` satt skickas varje rads kontrollsumma (bara den) till en
  tidsstämpeltjänst. `kapacitet seals timestamp` hämtar de tidsstämplar som fortfarande saknas.
- `kapacitet seals rotate-key` byter signeringsnyckel. Bytet signeras av både den gamla och den
  nya nyckeln.

Den publika nyckeln följer med i underlaget till Ei och i studiernas manifest, så den som får
underlaget kan kontrollera det själv. En signatur är inte en betrodd tid; det är tidsstämpeln.

## Säkerhetskopiering

```bash
kapacitet instance check                        # kontrollerar installationen; slutar med 1 vid fel
kapacitet instance backup <tom mapp>            # säkerhetskopian, med signeringsnyckeln för sig
kapacitet instance backup <tom mapp> --key-out <annan mapp>   # nyckeln i en egen, skyddad mapp
kapacitet instance restore <mapp>               # återställer till en tom installation
```

Säkerhetskopian tar med kön, ansökningarna, inställningarna, beviskedjan och de sparade
bedömningarna. Nätet och dess resultat räknas om och ingår inte. Utan databas tas kopian av
`data/requests/`: stoppa servern först, kommandot vägrar köra bredvid den. Signeringsnyckeln är hemlig: förvara
den åtskild från kopian. Återställningen kontrollerar varje fils kontrollsumma först och skriver
ingenting om något är skadat. Prova en återställning till en tom testinstallation då och då; en
säkerhetskopia bevisar sig först när den har återställts.

**Gallring.** `kapacitet purge --older-than <dagar> --dry-run` visar vilka sparade bedömningar som
är äldre än gränsen; utan `--dry-run` tas de bort. Deras sigill raderas, men kedjan behåller
kontrollsumman och förblir giltig. En bedömning som ett beslut i kön eller en väntande ansökan
bygger på behålls. Hur länge bedömningar sparas bestämmer nätbolaget.

Mer för den som driver installationen: [deployment.md](deployment.md) och
[postgres.md](postgres.md).
