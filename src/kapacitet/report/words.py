"""The report's own words, in Swedish and English, side by side.

Every text the report prints that is not a figure is here, one entry per text with both languages,
so the two cannot drift apart: tests/test_report_pdf.py checks that every entry has both, with the
same placeholders, and that no code of the engine reaches the page untranslated (`CODES`). The
Swedish has not been reviewed by a native speaker; the report says so (language.NOT_REVIEWED_SV).
"""

from __future__ import annotations

LANGUAGES = ("sv", "en")

W: dict[str, dict[str, str]] = {
    # ---- the page
    "doc.kind": {"sv": "Kapacitetsstudie · Rapport", "en": "Hosting capacity study · Report"},
    "doc.kicker": {"sv": "KAPACITETSSTUDIE", "en": "HOSTING CAPACITY STUDY"},
    "doc.title": {"sv": "Kapacitetsrapport", "en": "Capacity report"},
    "doc.subtitle": {"sv": "Lågspänningsnät · {customers} kunder på {feeders} utgående ledningar · transformator {trafo}",
                     "en": "Low-voltage network · {customers} customers on {feeders} feeders · transformer {trafo}"},
    "doc.page": {"sv": "Sida {n} av {of}", "en": "Page {n} of {of}"},
    "doc.footer": {"sv": "{number} · {name} · metod {method} · Kapacitet+ {version}",
                   "en": "{number} · {name} · method {method} · Kapacitet+ {version}"},
    "doc.draft": {"sv": "UTKAST, inte signerad", "en": "DRAFT, not signed"},
    "doc.computedWith": {"sv": "beräknad med Kapacitet+", "en": "computed with Kapacitet+"},
    # a study's run
    "run.title": {"sv": "Kapacitetsstudie {run} – {name}", "en": "Capacity study {run} – {name}"},
    "rec.title": {"sv": "Bedömning av en ansökan – {house}", "en": "Assessment of a request – {house}"},
    "run.kicker": {"sv": "KAPACITETSSTUDIE AV MÅNGA STATIONER", "en": "STUDY OF MANY STATIONS"},
    "run.kind": {"sv": "Körning {run} · Rapport", "en": "Run {run} · Report"},
    "run.subtitle": {"sv": "{n} nätstationer · studie {study}", "en": "{n} substations · study {study}"},
    "run.footer": {"sv": "Kapacitet+ {version} · metod {method}", "en": "Kapacitet+ {version} · method {method}"},
    "run.status.signed": {"sv": "SIGNERAD", "en": "SIGNED"},
    "run.h.stations": {"sv": "1. Nätstationer", "en": "1. Substations"},
    "run.summary": {"sv": "{n} nätstationer, {c} kunder.", "en": "{n} substations, {c} customers."},
    "run.t.station": {"sv": "Nätstation", "en": "Substation"},
    "run.t.customers": {"sv": "Kunder", "en": "Customers"},
    "run.t.generation": {"sv": "Produktion, kW", "en": "Generation, kW"},
    "run.t.consumption": {"sv": "Förbrukning, kW", "en": "Consumption, kW"},
    "run.t.limit": {"sv": "Begränsar", "en": "Binds"},
    "run.t.validation": {"sv": "Validering", "en": "Validation"},
    "run.h.method": {"sv": "2. Metod", "en": "2. Method"},
    "run.method": {"sv": "Metodversion {v} (programmet räknar med {code}); percentil {p}; mellanspänningsbandet {lo}–{hi} pu.",
                   "en": "Method version {v} (the program computes {code}); percentile {p}; the MV band {lo}–{hi} pu."},
    "run.h.signature": {"sv": "3. Signatur", "en": "3. Signature"},
    "run.signed": {"sv": "Signerad av {by} {at} UTC; förseglad som {seal} (rad {seq}) i studiens beviskedja.",
                   "en": "Signed by {by} {at} UTC; sealed as {seal} (line {seq}) in the study's chain of evidence."},
    "run.verify": {"sv": "Kontrollera med kapacitet seals verify i studiens mapp; sigillets kontrollsumma börjar {digest}.",
                   "en": "Verify with kapacitet seals verify in the study's folder; the seal's digest begins {digest}."},
    "run.unsigned": {"sv": "Körningen är inte signerad.", "en": "The run is not signed."},
    "run.pub.none": {"sv": "Publiceringen: inte publicerad.", "en": "Publication: not published."},
    "run.pub.draft": {"sv": "Publiceringen: utkast.", "en": "Publication: draft."},
    "run.pub.signed": {"sv": "Publiceringen: signerad.", "en": "Publication: signed."},
    "run.pub.published": {"sv": "Publiceringen: publicerad.", "en": "Publication: published."},
    # a request's record
    "rec.kicker": {"sv": "ANSÖKAN OM ANSLUTNING", "en": "CONNECTION REQUEST"},
    "rec.kind": {"sv": "Bedömning · Protokoll", "en": "Assessment · Record"},
    "rec.subtitle": {"sv": "Ansökan: {asked}", "en": "Asked for: {asked}"},
    "rec.status.sealed": {"sv": "FÖRSEGLAD", "en": "SEALED"},
    "rec.h.request": {"sv": "1. Ansökan och huset", "en": "1. The request and the house"},
    "rec.house": {"sv": "Hus", "en": "House"},
    "rec.asked": {"sv": "Ansökan", "en": "Asked for"},
    "rec.situation": {"sv": "Nätläget den möter", "en": "The grid it meets"},
    "rec.base.queue": {"sv": "{base} plus {n} godkända i kön", "en": "{base} plus {n} approved in the queue"},
    "rec.fuseNow": {"sv": "Husets huvudsäkring", "en": "The house's main fuse"},
    "rec.feeder": {"sv": "Utgående ledning", "en": "Feeder"},
    "rec.distance": {"sv": "Avstånd från nätstationen", "en": "Distance from the substation"},
    "rec.ask.bat": {"sv": "batteri {kwh} kWh", "en": "battery {kwh} kWh"},
    "rec.h.verdicts": {"sv": "2. Bedömningen", "en": "2. The assessment"},
    "rec.study": {"sv": "Studie", "en": "Study"},
    "rec.verdict": {"sv": "Utfall", "en": "Verdict"},
    "rec.static": {"sv": "Statisk studie", "en": "Static study"},
    "rec.hourly": {"sv": "Timstudie", "en": "Hourly study"},
    "rec.hourly.fits": {"sv": "ingen timme över en gräns under {n} väderår", "en": "no hour over a limit in {n} weather years"},
    "rec.hourly.over": {"sv": "{h} timmar över en gräns under {n} väderår", "en": "{h} hours over a limit in {n} weather years"},
    "rec.fuse": {"sv": "Huvudsäkringen bär det som söks", "en": "The main fuse carries what is asked for"},
    "rec.phases": {"sv": "Fasbalansen håller", "en": "The phase balance holds"},
    "rec.part.pv": {"sv": "sol", "en": "solar"},
    "rec.part.ev": {"sv": "laddare", "en": "charger"},
    "rec.part.hp": {"sv": "värmepump", "en": "heat pump"},
    "rec.yes": {"sv": "ja", "en": "yes"},
    "rec.no": {"sv": "nej", "en": "no"},
    "rec.h.years": {"sv": "Timmar över en gräns per väderår", "en": "Hours over a limit by weather year"},
    "rec.year": {"sv": "Väderår", "en": "Weather year"},
    "rec.pvHours": {"sv": "Sol", "en": "Solar"},
    "rec.evHours": {"sv": "Laddare", "en": "Charger"},
    "rec.hpHours": {"sv": "Värmepump", "en": "Heat pump"},
    "rec.verified": {"sv": "Kontrollerad med den olinjära lastflödesberäkningen för {years}: {checked} timmar.",
                     "en": "Checked with the nonlinear power flow for {years}: {checked} hours."},
    "rec.h.seal": {"sv": "3. Sigill", "en": "3. Seal"},
    "rec.seal": {"sv": "Bedömningen är förseglad som rad {seq} i beviskedjan; kontrollsumman börjar {digest}.",
                 "en": "The assessment is sealed as line {seq} of the chain of evidence; its digest begins {digest}."},
    "rec.seal.verify": {"sv": "Kontrollera med kapacitet seals verify.", "en": "Verify with kapacitet seals verify."},
    "rec.unsealed": {"sv": "Bedömningen är inte förseglad.", "en": "The assessment is not sealed."},
    "doc.synthetic": {"sv": "Kabelnätets data och hushållens last är syntetiska i det här projektet.",
                      "en": "The cable network and the household load of this project are synthetic."},
    "doc.synthetic.short": {"sv": "Syntetiskt nät och syntetisk last", "en": "Synthetic network and load"},
    # the language note (language.NOT_REVIEWED_SV) in a few words, for the PDF's foot; the body has it whole
    "doc.notReviewed.short": {"sv": "Svenskan är inte granskad av någon med svenska som modersmål",
                              "en": "The Swedish has not been read by a native speaker"},
    "doc.reference": {"sv": "Väder och priser från referensplatsen.", "en": "Weather and prices from the reference site."},
    "doc.site": {"sv": "Väder från SMHI STRÅNG vid {lat}, {lon} och temperatur från station {station}; priser för elområde {zone}.",
                 "en": "Weather from SMHI STRÅNG at {lat}, {lon} and temperature from station {station}; prices of bidding zone {zone}."},
    "missing": {"sv": "Inte beräknat för projektet.", "en": "Not computed for this project."},

    # ---- 1 summary
    "fig.static": {"sv": "Ny solel, statisk studie (värsta fall)", "en": "New solar, static study (worst case)"},
    "fig.hourly": {"sv": "Ny solel, timstudie (utan styrning)", "en": "New solar, hourly study (no control)"},
    "fig.chargers": {"sv": "Nya laddare på {kw} kW, timstudie", "en": "New {kw} kW home chargers, hourly study"},
    "fig.p1090": {"sv": "P10–P90 {lo}–{hi} kW", "en": "P10–P90 {lo}–{hi} kW"},
    "fig.gain": {"sv": "{med} % över den statiska studien i medianordningen ({lo} till {hi} %)",
                 "en": "{med} % over the static study in the median order ({lo} to {hi} %)"},
    "fig.less": {"sv": "{med} % under den statiska metoden i medianordningen ({lo} till {hi} %)",
                 "en": "{med} % under the static method in the median order ({lo} to {hi} %)"},
    "fig.chargersBy": {"sv": "{lo}–{hi} beroende på när bilarna laddar",
                       "en": "{lo}–{hi} by when the cars charge"},
    "fig.chargersNote": {"sv": "vid ankomst; statisk konvention {flat} · P10–P90 {lo}–{hi}",
                         "en": "on arrival; static convention {flat} · P10–P90 {lo}–{hi}"},
    "unit.chargers": {"sv": "laddare", "en": "chargers"},
    "bars.static": {"sv": "Statisk studie, värsta fall", "en": "Static study, worst case"},
    "bars.hourly": {"sv": "Timstudie, utan styrning", "en": "Hourly study, no control"},
    "bars.caption": {"sv": "kW AC ny solel; strecket visar 10:e till 90:e percentilen över anslutningsordningarna",
                     "en": "kW AC of new solar; the whisker spans the 10th to 90th percentile over the adoption orders"},
    "h.limits": {"sv": "Vad som begränsar nätet", "en": "What limits the network"},
    "limits.trafo": {"sv": "Produktionen begränsas av transformatorn (bakmatning): hus {n} i den visade anslutningsordningen skulle överlasta den under {h} h år {year}, med mellanspänningen på {mv} pu.",
                     "en": "Generation is limited by the transformer (reverse power): house {n} of the adoption order shown would overload it in {h} h of {year}, with the MV voltage at {mv} pu."},
    "limits.line": {"sv": "Produktionen begränsas av en kabel: hus {n} i den visade anslutningsordningen skulle överlasta den under {h} h år {year}, med mellanspänningen på {mv} pu.",
                    "en": "Generation is limited by a cable: house {n} of the adoption order shown would overload it in {h} h of {year}, with the MV voltage at {mv} pu."},
    "limits.voltage": {"sv": "Produktionen begränsas av spänningen: hus {n} i den visade anslutningsordningen skulle höja den över gränsen under {h} h år {year}, med mellanspänningen på {mv} pu.",
                       "en": "Generation is limited by the voltage: house {n} of the adoption order shown would raise it above its limit in {h} h of {year}, with the MV voltage at {mv} pu."},
    "limits.fitsAll": {"sv": "Ingenting begränsar: varje hus får plats med sin solel, fast, under varje timme.",
                       "en": "Nothing limits: every house's solar fits, firm, in every hour."},
    "limits.unknown": {"sv": "Hus {n} i den visade anslutningsordningen bryter en gräns något väderår; kontrollen anger inte vilken.",
                       "en": "House {n} of the adoption order shown breaks a limit in some weather year; the check does not say which."},
    "limits.holds": {"sv": "Med timstudiens {houses} hus ligger ingen timme under de {years} väderåren ({first}–{last}) över en gräns, i någon ände av mellanspänningsbandet {lo}–{hi} pu, och ingen begränsas.",
                     "en": "With the hourly study's {houses} houses, no hour of the {years} weather years ({first}–{last}) is above a limit at either end of the MV band {lo}–{hi} pu, and nobody is curtailed."},
    "limits.staticAbove": {"sv": "Den statiska metoden medger {n} hus ({kw} kW) fler än timstudien bär i den här ordningen: med dem överskrids en gräns under {h} timmar av väderserien.",
                           "en": "The static method admits {n} houses ({kw} kW) more than the hourly study carries in this order: with them a limit is exceeded in {h} hours of the weather record."},
    "h.verification": {"sv": "Verifiering av timstudiens hus", "en": "Verification of the hourly study's houses"},
    "ver.check": {"sv": "Kontroll", "en": "Check"},
    "ver.result": {"sv": "Resultat", "en": "Result"},
    "ver.limit": {"sv": "Gräns", "en": "Limit"},
    "ver.verdict": {"sv": "Utfall", "en": "Verdict"},
    "ver.pass": {"sv": "Godkänd", "en": "Pass"},
    "ver.fail": {"sv": "Underkänd", "en": "Fail"},
    "ver.hours": {"sv": "Timmar över en gräns", "en": "Hours above a limit"},
    "ver.hoursOf": {"sv": "0 h av {n}", "en": "0 h of {n}"},
    "ver.trafo": {"sv": "Högsta belastning på transformatorn", "en": "Highest transformer loading"},
    "ver.line": {"sv": "Högsta belastning på en kabel", "en": "Highest cable loading"},
    "ver.vmax": {"sv": "Högsta spänning i en anslutningspunkt", "en": "Highest voltage at a connection point"},
    "ver.vmin": {"sv": "Lägsta spänning i en anslutningspunkt ({year})", "en": "Lowest voltage at a connection point ({year})"},
    "ver.scope": {"sv": "Varje timme under {years} väderår i båda ändarna av mellanspänningsbandet ({n} timtillstånd), löst med fullständig lastflödesberäkning; spänningsgränsen är {raw} pu minus planeringsmarginalen.",
                  "en": "Every hour of {years} weather years at both ends of the MV band ({n} hour states), solved with the full power flow; the voltage limit is {raw} pu less the planning margin."},
    "ver.scopeYear": {"sv": "Referensåret {year}, varje timme löst med fullständig lastflödesberäkning.",
                      "en": "The reference year {year}, every hour solved with the full power flow."},
    "h.identity": {"sv": "Studiens identitet", "en": "Study identification"},
    "id.number": {"sv": "Rapportnummer", "en": "Report no."},
    "id.computed": {"sv": "Beräknad", "en": "Computed"},
    "id.years": {"sv": "Väderår", "en": "Weather years"},
    "id.orders": {"sv": "Anslutningsordningar", "en": "Adoption orders"},
    "id.method": {"sv": "Metodversion", "en": "Method version"},
    "id.software": {"sv": "Program", "en": "Software"},
    "id.fingerprint": {"sv": "Fingeravtryck för indata", "en": "Input fingerprint"},
    "id.status": {"sv": "Status", "en": "Status"},
    "h.scope": {"sv": "Omfattning", "en": "Scope"},
    "scope.text": {"sv": "Rapporten anger hur mycket ny solel och ny förbrukning lågspänningsnätet bakom en nätstation kan ta emot innan en spännings- eller belastningsgräns passeras, enligt den statiska studien och enligt timstudien. Den är ett underlag för planering och för svar på anslutningsärenden; den ersätter inte nätbolagets egen bedömning av ett ärende. Avsnitt 2 till 5 ger indata, kriterier, resultat, metod, uppgifternas ursprung och hur varje siffra kan spåras.",
                   "en": "This report states how much new solar and new consumption the low-voltage network behind one secondary substation takes before a voltage or a loading limit is passed, by the static study and by the hourly study. It is a basis for planning and for answering connection requests; it does not replace the grid company's own assessment of an application. Sections 2 to 5 give the inputs, the criteria, the results, the method, the origin of the data and how to trace every figure."},
    "h.approval": {"sv": "Godkännande", "en": "Approval"},
    "sign.prepared": {"sv": "Upprättad av", "en": "Prepared by"},
    "sign.checked": {"sv": "Granskad av", "en": "Checked by"},
    "sign.approved": {"sv": "Godkänd av", "en": "Approved by"},
    "sign.line": {"sv": "Namn, roll, datum", "en": "Name, role, date"},

    # ---- 2 inputs and criteria
    "h.inputs": {"sv": "2. Indata och kriterier", "en": "2. Input data and criteria"},
    "h.network": {"sv": "Nätet", "en": "The network"},
    "t.item": {"sv": "Uppgift", "en": "Item"},
    "t.value": {"sv": "Värde", "en": "Value"},
    "net.customers": {"sv": "Kunder", "en": "Customers"},
    "net.feeders": {"sv": "Utgående ledningar", "en": "Feeders"},
    "net.cabinets": {"sv": "Kabelskåp", "en": "Cable cabinets"},
    "net.buses": {"sv": "Noder", "en": "Buses"},
    "net.lines": {"sv": "Ledningar", "en": "Cable sections"},
    "net.main": {"sv": "Matarkabel", "en": "Main cable"},
    "net.service": {"sv": "Servisledningar", "en": "Service cables"},
    "net.farthest": {"sv": "Kund längst bort", "en": "Farthest customer"},
    "net.trafo": {"sv": "Transformator", "en": "Transformer"},
    "net.existing": {"sv": "Befintlig solel", "en": "Existing solar"},
    "net.years": {"sv": "Väderår", "en": "Weather years"},
    "net.orders": {"sv": "Anslutningsordningar", "en": "Adoption orders"},
    "h.criteria": {"sv": "Kriterier och antaganden", "en": "Criteria and assumptions"},
    "t.criterion": {"sv": "Kriterium", "en": "Criterion"},
    "t.basis": {"sv": "Grund", "en": "Basis"},
    "tag.regulation": {"sv": "Föreskrift", "en": "Regulation"},
    "tag.sourced": {"sv": "Källa", "en": "Source"},
    "tag.library": {"sv": "Standarddata", "en": "Library"},
    "tag.derived": {"sv": "Härlett", "en": "Derived"},
    "tag.team-assumption": {"sv": "Antagande", "en": "Assumption"},
    "tag.dso": {"sv": "Nätbolagets metod", "en": "The DSO's method"},
    "crit.static_pv": {"sv": "Solcellseffekt i den statiska ögonblicksbilden", "en": "Solar output in the static snapshot"},
    "crit.static_pv.value": {"sv": "{v} × AC-märkeffekt", "en": "{v} × AC rating"},
    "crit.static_load": {"sv": "Hushållslast i den statiska ögonblicksbilden", "en": "Household load in the static snapshot"},
    "crit.rise": {"sv": "Största spänningshöjning från ny produktion", "en": "Largest voltage rise from new generation"},
    "crit.rise.none": {"sv": "inget eget krav", "en": "no criterion of its own"},
    "crit.loading": {"sv": "Högsta belastning, båda studierna", "en": "Highest loading, both studies"},
    "crit.vband": {"sv": "Spänning i kundens anslutningspunkt", "en": "Voltage at the customer's connection point"},
    "crit.vmargin": {"sv": "Planeringsmarginal på spänningsgränserna", "en": "Planning margin on the voltage limits"},
    "crit.mvband": {"sv": "Mellanspänningens planeringsband", "en": "Planning band of the MV voltage"},
    "crit.peakloss": {"sv": "Solcellsförluster vid toppeffekt (kapacitet)", "en": "Solar losses at the peak (capacity)"},
    "crit.yearloss": {"sv": "Solcellsförluster över året (energi)", "en": "Solar losses over the year (energy)"},
    "crit.wind": {"sv": "Vindhastighet för celltemperaturen", "en": "Wind for the cell temperature"},
    "crit.dcac": {"sv": "Solcellernas DC/AC-kvot", "en": "Solar DC/AC ratio"},
    "crit.charger": {"sv": "Laddare för elbil", "en": "EV charger"},
    "crit.vlow": {"sv": "Marginal under den undre spänningsgränsen", "en": "Margin under the lower voltage limit"},
    "crit.vlow.measured": {"sv": "{lo}–{hi} % per anslutningspunkt, mätt", "en": "{lo}–{hi} % by connection point, measured"},
    "crit.vlow.fixed": {"sv": "{v} pu i varje punkt", "en": "{v} pu at every point"},
    "crit.conductor": {"sv": "Ledartemperatur för kabelresistanserna", "en": "Conductor temperature of the cable resistances"},
    "crit.pvpf": {"sv": "Effektfaktor som krävs av växelriktarna", "en": "Power factor required of the inverters"},
    "crit.pvpf.none": {"sv": "1 (ingen reaktiv effekt)", "en": "1 (no reactive power)"},
    "crit.pvpf.value": {"sv": "cos φ {v}, reaktiv effekt tas upp", "en": "cos φ {v}, absorbing"},
    "crit.overload": {"sv": "Kortvarig överlast som godtas i timstudien", "en": "Brief overloads admitted in the hourly study"},
    "crit.overload.none": {"sv": "ingen: ingen timme över gränsen", "en": "none: no hour above the limit"},
    "crit.overload.trafo": {"sv": "transformatorn {h} h/år upp till {cap} %", "en": "the transformer {h} h/yr up to {cap} %"},
    "crit.overload.line": {"sv": "en kabel {h} h/år upp till {cap} %", "en": "a cable {h} h/yr up to {cap} %"},
    "crit.consrule": {"sv": "Befintlig last i den statiska förbrukningsstudien",
                      "en": "Existing load in the static study of consumption"},
    "crit.consrule.peak": {"sv": "den simulerade topptimmen", "en": "the simulated peak hour"},
    "crit.consrule.velander": {"sv": "Velander, sträcka för sträcka (k1 = {k1}, k2 = {k2})",
                               "en": "Velander, section by section (k1 = {k1}, k2 = {k2})"},
    "crit.evco": {"sv": "Andel av märkeffekten som en ny laddare räknas med (statiskt)",
                  "en": "Share of its rating a new charger counts for (static)"},
    "rule.min_daytime_summer": {"sv": "varje hushålls lägsta last dagtid på sommaren (maj–augusti, kl. 10–16)",
                                "en": "each household's lowest load on summer days (May–August, 10–16)"},
    "rule.no_load": {"sv": "ingen hushållslast", "en": "no household load"},
    "rule.fixed_per_customer": {"sv": "en fast last per kund, nätbolagets egen siffra",
                                "en": "a fixed load per customer, the DSO's own figure"},
    "crit.profile": {"sv": "Den statiska metoden angavs av: {source}.", "en": "The static method was set by: {source}."},
    "crit.default": {"sv": "Den statiska metoden är standardprofilen: dagens statiska studie, med varje anläggning på full märkeffekt samtidigt mot varje hushålls lägsta sommarlast.",
                     "en": "The static method is the default profile: today's static study, every system at its full rating at once against each household's lowest summer load."},
    "crit.both": {"sv": "Gränserna för spänning och belastning gäller i båda studierna. Det som skiljer dem åt är underlaget: en antagen ögonblicksbild eller varje timme i väderserien. Timstudien kör varje timme i varje väderår med fullständig lastflödesberäkning och utan styrning; en anslutning den godkänner är fast.",
                  "en": "The voltage and loading limits hold in both studies. What sets them apart is what they look at: an assumed snapshot, or every hour of the weather record. The hourly study runs every hour of every weather year with the full power flow and with no control; a connection it approves is firm."},
    "h.plan": {"sv": "Nätet med årets högsta belastning", "en": "The network at its highest loading of the year"},
    "plan.caption": {"sv": "Varje ledning är färgad efter sin högsta belastning år {year} med timstudiens hus, och husen efter vilken studie som ansluter dem. Mellanspänning {mv} pu.",
                     "en": "Each section coloured by its highest loading of {year} with the hourly study's houses; the houses by the study that connects them. MV voltage {mv} pu."},
    "key.static": {"sv": "Solel enligt den statiska studien", "en": "Solar by the static study"},
    "key.hourly": {"sv": "Solel som timstudien lägger till", "en": "Solar the hourly study adds"},
    "key.none": {"sv": "Ingen solel", "en": "No solar"},
    "key.substation": {"sv": "Nätstation", "en": "Substation"},
    "key.loading": {"sv": "Ledningens belastning", "en": "Section loading"},

    # ---- 3 generation
    "h.generation": {"sv": "3. Resultat: produktion", "en": "3. Results: generation"},
    "h.orders": {"sv": "Kapacitet per anslutningsordning", "en": "Capacity per adoption order"},
    "orders.caption": {"sv": "kW AC ny solel i var och en av de {n} anslutningsordningarna, sorterade efter timstudien. Linjerna är medianerna.",
                       "en": "kW AC of new solar in each of the {n} adoption orders, sorted by the hourly study. The lines are the medians."},
    "t.measure": {"sv": "Mått", "en": "Measure"},
    "t.median": {"sv": "Median", "en": "Median"},
    "t.p1090": {"sv": "P10–P90", "en": "P10–P90"},
    "t.minmax": {"sv": "Min–max", "en": "Min–max"},
    "t.houses": {"sv": "Hus (median)", "en": "Houses (median)"},
    "row.static": {"sv": "Ny solcellseffekt, statisk studie (kW)", "en": "New solar, static study (kW)"},
    "row.hourly": {"sv": "Ny solcellseffekt, timstudie (kW)", "en": "New solar, hourly study (kW)"},
    "gen.band": {"sv": "Varje siffra är den lägre av mellanspänningsbandets två ändar, {lo} och {hi} pu: den övre änden begränsar i {a} av {n} ordningar.",
                 "en": "Each figure is the lower of the two ends of the MV band, {lo} and {hi} pu: the high end binds in {a} of {n} orders."},
    "gen.single": {"sv": "Beräknat med mellanspänningen på {v} pu.", "en": "Computed with the MV voltage at {v} pu."},
    "gen.shown": {"sv": "Resten av rapporten visar anslutningsordning {order}, den ordning vars timkapacitet är medianen: {s} hus enligt den statiska studien och {h} enligt timstudien.",
                  "en": "The rest of the report shows adoption order {order}, the one whose hourly capacity is the median: {s} houses by the static study and {h} by the hourly study."},
    "h.trafoYear": {"sv": "Transformatorns belastning under år {year}", "en": "The transformer's loading over {year}"},
    "heat.caption": {"sv": "Belastning i procent av märkeffekten, timme för timme (lodrätt, 0–24) och dag för dag (vågrätt), med timstudiens hus och mellanspänningen på {mv} pu.",
                     "en": "Loading in per cent of the rating, hour by hour (vertical, 0–24) and day by day (horizontal), with the hourly study's houses and the MV voltage at {mv} pu."},
    "duration.caption": {"sv": "Varaktighetskurva: andelen av årets timmar med minst den belastningen.",
                         "en": "Duration curve: the share of the year's hours with at least that loading."},
    "duration.x": {"sv": "andel av årets timmar, %", "en": "share of the year's hours, %"},
    "duration.y": {"sv": "belastning, %", "en": "loading, %"},
    "h.feeders": {"sv": "Per utgående ledning", "en": "By feeder"},
    "f.feeder": {"sv": "Utgående ledning", "en": "Feeder"},
    "f.customers": {"sv": "Kunder", "en": "Customers"},
    "f.length": {"sv": "Matarkabel, m", "en": "Main cable, m"},
    "f.static": {"sv": "Statisk, kW", "en": "Static, kW"},
    "f.hourly": {"sv": "Timstudie, kW", "en": "Hourly, kW"},
    "f.loading": {"sv": "Högsta belastning, %", "en": "Highest loading, %"},
    "f.vmax": {"sv": "Högsta U, pu", "en": "Highest U, pu"},
    "f.vmin": {"sv": "Lägsta U, pu", "en": "Lowest U, pu"},
    "f.fuse": {"sv": "Säkring, A", "en": "Head fuse, A"},
    "f.fuse.note": {"sv": "Säkringen i början av den utgående ledningen är gränsen för dess första sträcka där den är lägre än kabelns belastbarhet.",
                    "en": "A feeder's head fuse is the limit of its first section where it is below the cable's rating."},

    # ---- 4 detail, consumption, sensitivity
    "h.detail": {"sv": "4. Detaljer, förbrukning och känslighet", "en": "4. Detail, consumption and sensitivity"},
    "h.busiest": {"sv": "Transformatorns mest belastade timme", "en": "The transformer's busiest hour"},
    "b.when": {"sv": "Tidpunkt (UTC+1)", "en": "Time (UTC+1)"},
    "b.loading": {"sv": "Belastning", "en": "Loading"},
    "b.power": {"sv": "Effekt genom transformatorn", "en": "Power through the transformer"},
    "b.reverse": {"sv": "bakmatning mot mellanspänningsnätet", "en": "reverse"},
    "b.forward": {"sv": "matning från mellanspänningsnätet", "en": "forward"},
    "b.pv": {"sv": "Solel i nätet", "en": "Solar in the network"},
    "b.load": {"sv": "Last i nätet", "en": "Load in the network"},
    "b.vrange": {"sv": "Spänning i anslutningspunkterna", "en": "Voltage at the connection points"},
    "b.above": {"sv": "Timmar över 50, 80, 90 och 100 %", "en": "Hours above 50, 80, 90 and 100 %"},
    "h.sections": {"sv": "De mest belastade ledningarna", "en": "The most loaded sections"},
    "s.line": {"sv": "Ledning", "en": "Section"},
    "s.type": {"sv": "Typ", "en": "Type"},
    "s.length": {"sv": "Längd, m", "en": "Length, m"},
    "s.loading": {"sv": "Belastning, %", "en": "Loading, %"},
    "s.when": {"sv": "Tidpunkt", "en": "Time"},
    "h.voltages": {"sv": "De högsta spänningarna", "en": "The highest voltages"},
    "v.customer": {"sv": "Kund", "en": "Customer"},
    "v.dist": {"sv": "Avstånd, m", "en": "Distance, m"},
    "v.voltage": {"sv": "Spänning, pu", "en": "Voltage, pu"},
    "h.consumption": {"sv": "Ny förbrukning", "en": "New consumption"},
    "cons.lead": {"sv": "Hur många nya laddare, värmepumpar eller konstanta laster nätet klarar, hus för hus, innan en timme i väderserien bryter en gräns på förbrukningssidan. Ingen solel räknas.",
                  "en": "How many new chargers, heat pumps or constant loads the street takes, house after house, before an hour of the record breaks a limit on the import side. Nobody's solar is counted."},
    "cons.mv": {"sv": "Beräknat i den nedre änden av mellanspänningsbandet, {mv} pu.",
                "en": "Computed at the low end of the MV band, {mv} pu."},
    "cons.device": {"sv": "Förbrukning", "en": "Consumption"},
    "cons.hourly": {"sv": "Antal enligt timstudien", "en": "Count by the hourly study"},
    "cons.convention": {"sv": "Statisk konvention", "en": "Static convention"},
    "cons.ev": {"sv": "Laddare för elbil", "en": "EV chargers"},
    "cons.hp": {"sv": "Värmepumpar", "en": "Heat pumps"},
    "cons.by": {"sv": "Nya laddare, efter när de laddar", "en": "New chargers, by when they charge"},
    "cons.how": {"sv": "Hur de nya bilarna laddar", "en": "How the new cars charge"},
    "cons.static_convention": {"sv": "Statisk konvention: varje ny laddare med {kw} kW varje timme",
                               "en": "Static convention: every new charger at {kw} kW in every hour"},
    "cons.static_velander": {"sv": "Nätbolagets statiska metod: Velander sträcka för sträcka, varje ny laddare med {kw} kW",
                             "en": "The DSO's static method: Velander section by section, every new charger at {kw} kW"},
    "cons.night_start": {"sv": "Timrar som följer nattpriset: alla bilar börjar kl. 01:00",
                         "en": "Timers that follow the night price: every car starts at 01:00"},
    "cons.on_arrival": {"sv": "Ostyrt: varje bil börjar när den ansluts", "en": "Uncontrolled: each car starts when it is plugged in"},
    "cons.night_spread": {"sv": "Timrar utspridda över natten: varje bil börjar mellan kl. 23:00 och 03:00",
                          "en": "Timers spread over the night: start between 23:00 and 03:00"},
    "cons.behaviour": {"sv": "Samma gata, samma laddare och samma energi per bil: det som flyttar antalet är när bilarna börjar ladda.",
                       "en": "The same street, the same charger and the same energy per car: what moves the count is when the cars start."},
    "cons.night": {"sv": "De syntetiska hushållen drar {sim} % av sin medellast på natten; områdets uppmätta profil, som innehåller elvärme, {real} %. Nattraderna är optimistiska tills mätvärden används.",
                   "en": "The synthetic households draw {sim} % of their mean load at night; the measured profile of the area, which includes electric heating, {real} %. The night rows are optimistic until meter readings are used."},

    "cons.baseline": {"sv": "Dagens nät bryter redan en gräns på förbrukningssidan under {h} timmar av väderserien, så ingen ny last får plats förrän det är löst.",
                      "en": "Today's grid already breaks a limit on the import side in {h} hours of the record, so no new load fits until that is solved."},
    "h.sensitivity": {"sv": "Vad resultatet beror på", "en": "What the result depends on"},
    "sens.caption": {"sv": "Kapaciteten enligt varje studie när en indatauppgift ändras, anslutningsordning {order}. Punkterna visar grundfallet.",
                     "en": "The capacity by each study when one input changes, adoption order {order}. The dots mark the base case."},
    "sens.input": {"sv": "Indata", "en": "Input"},
    "sens.level": {"sv": "Nivå", "en": "Level"},
    "sens.base": {"sv": "Grundfall", "en": "Base case"},
    "sens.static": {"sv": "Statisk, kW", "en": "Static, kW"},
    "sens.hourly": {"sv": "Timstudie, kW", "en": "Hourly, kW"},
    "tor.mv_voltage": {"sv": "Mellanspänningen låst till ett värde", "en": "MV voltage held at one value"},
    "tor.v_margin": {"sv": "Planeringsmarginal för spänningen", "en": "Voltage planning margin"},
    "tor.trafo": {"sv": "Transformatorns märkeffekt", "en": "Transformer rating"},
    "tor.dcac": {"sv": "Solcellernas DC/AC-kvot", "en": "Solar DC/AC ratio"},
    "tor.minload": {"sv": "Minimilast i den statiska bilden", "en": "Minimum load in the static snapshot"},
    "tor.static_pv": {"sv": "Solel i den statiska bilden", "en": "Solar output in the static snapshot"},
    "tor.household": {"sv": "Hushållens förbrukning", "en": "Household demand"},
    "tor.pv_losses": {"sv": "Solcellsförluster i kapacitetsstudierna", "en": "Solar losses in the capacity studies"},
    "tor.pv_wind": {"sv": "Vind på modulerna", "en": "Wind on the modules"},
    "tor.conductor_temp": {"sv": "Ledartemperatur", "en": "Conductor temperature"},
    "tor.pv_pf": {"sv": "Växelriktarnas effektfaktor (reaktiv effekt tas upp)", "en": "Inverters' power factor (absorbing)"},
    "tor.overload": {"sv": "Kortvarig överlast av transformatorn godtas", "en": "Brief overloads of the transformer admitted"},
    "tor.hoursUpTo": {"sv": "h/år, upp till", "en": "h/yr, up to"},
    "tor.noLoad": {"sv": "(ingen last)", "en": "(no load)"},
    "h.decisions": {"sv": "Nätbolagets senaste beslut och timstudien", "en": "The DSO's recent decisions and the hourly study"},
    "dec.summary": {"sv": "{n} ärenden, bedömda {date} på samma sätt som programmet bedömer en ansökan i dag: nätbolaget "
                          "beviljade {dso}, den statiska studien godkänner {st} och timstudien {h}.",
                    "en": "{n} requests assessed on {date} as the application assesses one today: the DSO approved {dso}, "
                          "the static study approves {st}, the hourly study {h}."},
    "dec.agreement": {"sv": "Utfall", "en": "Outcome"},
    "t.count": {"sv": "Antal", "en": "Number"},
    "dec.agree.dso_no_hourly_yes": {"sv": "Avslagna av nätbolaget men ryms varje timme i väderåren",
                                    "en": "Refused by the DSO, carried by every hour of the record"},
    "dec.agree.dso_yes_hourly_no": {"sv": "Beviljade av nätbolaget men bryter en gräns någon timme",
                                    "en": "Approved by the DSO, breaking a limit in some hour"},
    "dec.agree.both_yes": {"sv": "Godkända av båda", "en": "Approved by both"},
    "dec.agree.both_no": {"sv": "Avslagna av båda", "en": "Refused by both"},
    "dec.case": {"sv": "Ärende", "en": "Case"},
    "dec.house": {"sv": "Hus", "en": "House"},
    "dec.asked": {"sv": "Ansökan", "en": "Asked for"},
    "dec.dso": {"sv": "Nätbolaget", "en": "The DSO"},
    "dec.hourly": {"sv": "Timstudien", "en": "Hourly study"},
    "dec.fits": {"sv": "ryms varje timme", "en": "fits every hour"},
    "dec.held": {"sv": "{h} h över en gräns", "en": "{h} h over a limit"},
    "dec.decision.approved": {"sv": "beviljad", "en": "approved"},
    "dec.decision.refused": {"sv": "avslag", "en": "refused"},
    "dec.decision.conditions": {"sv": "med villkor", "en": "with conditions"},
    "dec.ask.pv": {"sv": "{kwp} kWp sol", "en": "{kwp} kWp solar"},
    "dec.ask.ev": {"sv": "{kw} kW laddare", "en": "{kw} kW charger"},
    "dec.ask.hp": {"sv": "värmepump", "en": "heat pump"},
    "dec.ask.fuse": {"sv": "{a} A säkring", "en": "{a} A fuse"},
    "dec.note": {"sv": "Varje ärende bedöms mot nätet som det ser ut i dag enligt publiceringen, inte som det var när ärendet beslutades.",
                 "en": "Each request meets the grid as it is published today, not as it was when it was decided."},
    "tor.theYears": {"sv": "(årets)", "en": "(the year's)"},

    # ---- 5 method, data, traceability
    "h.method": {"sv": "5. Metod, data och spårbarhet", "en": "5. Method, data and traceability"},
    "h.methodShort": {"sv": "Metoden i fyra rader", "en": "The method in four lines"},
    "m.1": {"sv": "1. Statisk studie: en ögonblicksbild för sommaren (produktion) och en för vintern (förbrukning), som en anslutningsstudie görs i dag, med nätbolagets egna kriterier.",
            "en": "1. Static study: one summer snapshot (generation) and one winter snapshot (consumption), as a connection study is done today, with the DSO's own criteria."},
    "m.2": {"sv": "2. Timstudie: husen ansluter solel i slumpade, reproducerbara ordningar; ett antal hus godkänns om ingen timme något väderår bryter en gräns, i någon ände av mellanspänningsbandet.",
            "en": "2. Hourly study: houses add solar in seeded, reproducible orders; a deployment passes if no hour of any weather year breaks a limit at either end of the MV band."},
    "m.3": {"sv": "3. En linjär och försiktig sållning pekar ut timmarna nära en gräns; de löses med den olinjära lastflödesberäkningen. Det publicerade antalet kontrolleras sedan på varje timme.",
            "en": "3. A linear, conservative screen names the hours near a limit; those are solved with the nonlinear power flow. The published count is then checked on every hour."},
    "m.4": {"sv": "4. Den publicerade siffran är medianen över ordningarna; rapporten anger spridningen och vilken gräns som begränsar.",
            "en": "4. The published figure is the median over the orders; the report states its spread and the limit that binds."},
    "m.solar": {"sv": "Solelens timeffekt räknas med de förluster som gäller vid toppeffekt ({peak} %). Under väderserien når anläggningarna tillsammans som mest {share} % av sin AC-märkeffekt, som den statiska studien sätter till {static} %. En växelriktare begränsar under {clip} av {hours} timmar.",
                "en": "The hourly solar power uses the losses that hold at the peak ({peak} %). Over the record the fleet reaches at most {share} % of its AC rating, which the static study puts at {static} %. An inverter clips in {clip} of {hours} hours."},
    "m.flow": {"sv": "Lastflödet stämmer med pandapower inom {dv} pu i {n} jämförda driftfall.",
               "en": "The power flow agrees with pandapower within {dv} pu on {n} compared operating points."},
    "m.shape": {"sv": "Hushållslastens dygnsprofil mot eSetts uppmätta aggregat {year}: korrelation {corr}.",
                "en": "The household load's daily shape against eSett's measured aggregate {year}: correlation {corr}."},
    "m.noShape": {"sv": "Ingen validering mot uppmätta data finns för projektet.",
                  "en": "There is no validation against measured data for this project."},
    "h.origin": {"sv": "Uppgifternas ursprung", "en": "Where the data come from"},
    "o.datum": {"sv": "Uppgift", "en": "Data"},
    "o.source": {"sv": "Källa", "en": "Source"},
    "o.kind": {"sv": "Slag", "en": "Kind"},
    "o.real": {"sv": "Verklig", "en": "Real"},
    "o.synthetic": {"sv": "Syntetisk", "en": "Synthetic"},
    "o.model": {"sv": "Modell", "en": "Model"},
    "o.grid": {"sv": "Lågspänningsnätet", "en": "The low-voltage network"},
    "o.grid.reference": {"sv": "Hus och gator från OpenStreetMap; kablar, kabelskåp och säkringar är konstruerade",
                         "en": "Houses and streets from OpenStreetMap; cables, cabinets and fuses designed"},
    "o.grid.imported": {"sv": "Nätbolagets nätexport", "en": "The DSO's network export"},
    "o.weather": {"sv": "Solinstrålning och temperatur", "en": "Irradiance and temperature"},
    "o.weather.source": {"sv": "SMHI STRÅNG och SMHI:s mätstationer, {first}–{last}", "en": "SMHI STRÅNG and SMHI's stations, {first}–{last}"},
    "o.load": {"sv": "Hushållens last", "en": "Household load"},
    "o.load.source": {"sv": "Den syntetiska reserven av hushållsprofiler (CREST-modellen), {kwh} kWh per år i genomsnitt",
                      "en": "The synthetic pool of household profiles (the CREST model), a mean of {kwh} kWh per year"},
    "o.pv": {"sv": "Solelens produktion", "en": "Solar production"},
    "o.pv.source": {"sv": "pvlib med takens riktning och lutning", "en": "pvlib with each roof's orientation and tilt"},
    "o.ev": {"sv": "Elbilsladdning och värmepumpar", "en": "EV charging and heat pumps"},
    "o.ev.source": {"sv": "Simulerade körsträckor och ankomsttider; COP-modell efter utetemperaturen",
                    "en": "Simulated mileage and arrival times; a COP model on the outdoor temperature"},
    "h.notCovered": {"sv": "Vad rapporten inte omfattar", "en": "What the report does not cover"},
    "nc.1": {"sv": "Medelvärden per timme: toppar som varar kortare än en timme täcks bara av marginalerna på "
                    "spänningen, som kriterierna anger; en värmepump som slår till och från och en laddare som "
                    "startar mitt i en timme ingår inte i dem.",
             "en": "Hourly means: peaks shorter than an hour are covered only by the margins on the voltage the "
                   "criteria state; a heat pump's cycling and a charger starting inside an hour are not in them."},
    "nc.2": {"sv": "Balanserad trefasmodell: osymmetri mellan faserna ingår inte i siffrorna.",
             "en": "A balanced three-phase model: unbalance between the phases is not in the figures."},
    "nc.3": {"sv": "Mellanspänningsnätet ovanför nätstationen: det ingår bara som spänningsbandet vid nätstationen.",
             "en": "The MV network above the substation: it is only in the report as the voltage band at the substation."},
    "nc.4": {"sv": "Skydd och felströmmar: programmet har en egen kontroll som inte ingår här ({ok} av {n} utgående ledningar löser ut vid ett fel längst ut inom 5 s i modellen).",
             "en": "Protection and fault currents: the program has a check of its own that is not part of this report ({ok} of {n} feeders clear a remote fault within 5 s in the model)."},
    "h.trace": {"sv": "Version och signatur", "en": "Version and signature"},
    "tr.fingerprint": {"sv": "Fingeravtryck för indata (SHA-256)", "en": "Input fingerprint (SHA-256)"},
    "tr.libraries": {"sv": "Programbibliotek", "en": "Libraries"},
    "tr.commit": {"sv": "Programkod (commit)", "en": "Code (commit)"},
    "tr.same": {"sv": "Fingeravtrycket täcker nätets tabeller, antagandena och nätbolagets metodprofil. Två rapporter med samma fingeravtryck och samma metodversion ger samma siffror, och varje siffra i rapporten står i projektets resultatfiler.",
                "en": "The fingerprint covers the network's tables, the assumptions and the DSO's method profile. Two reports with the same fingerprint and the same method version give the same figures, and every figure of the report is in the project's result files."},
    "tr.unsigned": {"sv": "Rapporten är ett utkast tills en person har skrivit under den. En sparad rapport förseglas i "
                           "Studiefall, och signeras då även digitalt där installationen har en nyckel för det.",
                    "en": "The report is a draft until a person has signed it. A kept report is sealed in Study cases, and "
                          "then also signed digitally where the installation has a key for it."},
}

# ---- a study's run: the codes of its stations' table, in words
W.update({
    # the grid state an assessment met (engine/request.BASELINES), named as the screen names it
    "base.static": {"sv": "Statisk gräns nådd", "en": "Static limit reached"},
    "base.doe": {"sv": "Med dynamiska gränser", "en": "With envelopes"},
    "base.existing": {"sv": "Som anslutet i dag", "en": "As connected today"},
    "limit.voltage": {"sv": "spänningen", "en": "the voltage"},
    "limit.cable": {"sv": "en kabel", "en": "a cable"},
    "limit.transformer": {"sv": "transformatorn", "en": "the transformer"},
    "limit.nonconverged": {"sv": "lastflödet konvergerar inte", "en": "the power flow does not converge"},
    "limit.candidates": {"sv": "ingen: alla anläggningar ryms", "en": "none: every candidate fits"},
    "val.not_validated": {"sv": "inte validerad", "en": "not validated"},
    "val.not_measured": {"sv": "inga mätvärden", "en": "no measurements"},
    "val.no_criterion": {"sv": "jämförd, inget kriterium satt", "en": "compared, no criterion set"},
    "val.within": {"sv": "inom toleransen", "en": "within tolerance"},
    "val.outside": {"sv": "utanför toleransen", "en": "outside tolerance"},
})

# ---- a connection study (report/point.py)
W.update({
    "base.queue": {"sv": "Med kön", "en": "With the queue"},
    "np.kicker": {"sv": "ANSLUTNINGSSTUDIE", "en": "CONNECTION STUDY"},
    "np.kind": {"sv": "Anslutningsstudie · Rapport", "en": "Connection study · Report"},
    "np.title": {"sv": "Anslutningsstudie – {place}", "en": "Connection study – {place}"},
    "np.name": {"sv": "{what} vid {place}", "en": "{what} at {place}"},
    "np.subtitle": {"sv": "{project} · nätet: {situation} · {n} väderår",
                    "en": "{project} · the grid: {situation} · {n} weather years"},
    "np.footer": {"sv": "{number} · {place} · Kapacitet+ {version}", "en": "{number} · {place} · Kapacitet+ {version}"},
    "np.synthetic": {"sv": "Nätet och lasterna i det här projektet är syntetiska: siffrorna visar metoden, inte ett verkligt nät.",
                     "en": "The network and the loads of this project are synthetic: the figures show the method, not a real grid."},
    "np.ask.solar": {"sv": "{kw} solel", "en": "{kw} of solar"},
    "np.ask.battery": {"sv": "{kw} export från batteri", "en": "{kw} of battery export"},
    "np.ask.load": {"sv": "{kw} ny last", "en": "{kw} of new load"},
    "np.ask.household": {"sv": "ett hushåll på {kwh} kWh/år", "en": "a household of {kwh} kWh/yr"},
    "np.ask.and": {"sv": " och ", "en": " and "},
    "np.ask.nothing": {"sv": "En ny anslutning", "en": "A new connection"},
    "np.side.solar": {"sv": "Export av solel", "en": "Solar export"},
    "np.side.battery": {"sv": "Export med full effekt (batteriets urladdning)", "en": "Export at full power (a battery's discharge)"},
    "np.side.load": {"sv": "Ny last (import)", "en": "New load (import)"},
    "np.none": {"sv": "ingen", "en": "none"},
    "np.unit.ksekyr": {"sv": "kSEK/år", "en": "kSEK/yr"},

    # 1 summary
    "np.h.summary": {"sv": "1. Sammanfattning", "en": "1. Summary"},
    "np.k.firm": {"sv": "Fast anslutning, varje timme", "en": "Firm, in every hour"},
    "np.k.firm.note": {"sv": "av {asked} som söks; statisk studie {static}", "en": "of {asked} asked for; static study {static}"},
    "np.k.fits": {"sv": "Det som söks ryms", "en": "What is asked fits"},
    "np.k.fits.note": {"sv": "varje timme under {n} väderår, utan villkor", "en": "every hour of {n} weather years, without conditions"},
    "np.k.median": {"sv": "Begränsad energi, medianår", "en": "Energy held back, median year"},
    "np.k.median.note": {"sv": "{e} under {h} timmar", "en": "{e} in {h} hours"},
    "np.k.p90": {"sv": "Det sämsta året av tio", "en": "The worst year in ten"},
    "np.k.p90.note": {"sv": "90:e percentilen; sämst av {n} väderår {worst} %",
                      "en": "90th percentile; worst of {n} weather years {worst} %"},
    "np.k.value": {"sv": "Värde av begränsad energi", "en": "Value of the energy held back"},
    "np.k.value.note": {"sv": "spotpris, medel {years}", "en": "day-ahead price, mean {years}"},
    "np.k.hours": {"sv": "Begränsade timmar, medianår", "en": "Hours held back, median year"},
    "np.k.hours.note": {"sv": "{lo}–{hi} h efter väderår; {ev} tillfällen, längst {long} h i följd",
                        "en": "{lo}–{hi} h by weather year; {ev} events, at most {long} h in a row"},
    "np.ans.cond": {
        "sv": "Av {asked} som söks kan {firm} anslutas fast: så mycket ryms i varje timme av {n} väderår, kontrollerat med "
              "fullständig lastflödesberäkning. Över det kan anslutningen ges med villkor, och nätbolaget begränsar den då de "
              "timmar nätet saknar utrymme. Ett medianår blir det {h} timmar och {share} % av energin ({e}); det sämsta året av "
              "tio {p90} %. Det som begränsar mest är {cause}.",
        "en": "Of the {asked} asked for, {firm} can be connected firm: that much fits in every hour of {n} weather years, "
              "checked with a full power-flow calculation. Above it the connection can be offered with conditions, and the "
              "grid company limits it in the hours the grid has no room for it. In a median year that is {h} hours and {share} % "
              "of its energy ({e}); in the worst year in ten, {p90} %. What limits it most is {cause}."},
    "np.ans.fits": {"sv": "Allt som söks, {asked}, ryms i varje timme av {n} väderår; den fasta gränsen här är {firm}.",
                    "en": "All that is asked for, {asked}, fits in every hour of {n} weather years; the firm limit here is {firm}."},
    "np.ans.static": {"sv": "En statisk studie av den svåraste timmen skulle tillåta {static}; timstudien ger {more} % mer fast.",
                      "en": "A static study of the hardest hour would allow {static}; the hourly study gives {more} % more, firm."},
    "np.ans.size": {"sv": "En anslutning på högst {one} skulle förlora högst 1 % av energin ett medianår ({p90} det sämsta "
                          "året av tio), och en på högst {five} högst 5 %.",
                    "en": "A connection of up to {one} would lose no more than 1 % of its energy in a median year ({p90} in "
                          "the worst year in ten), and one of up to {five} no more than 5 %."},
    "np.ans.size.beyond": {"sv": "En anslutning på högst {one} skulle förlora högst 1 % av energin ett medianår ({p90} det sämsta "
                                 "året av tio), och även {five}, den största storlek som prövas, förlorar högst 5 %.",
                           "en": "A connection of up to {one} would lose no more than 1 % of its energy in a median year ({p90} in "
                                 "the worst year in ten), and even {five}, the largest size tried, loses no more than 5 %."},
    "np.s.atMost": {"sv": "högst {v} %", "en": "at most {v} %"},
    "np.s.orMore": {"sv": "{kw} eller mer", "en": "{kw} or more"},
    "np.ans.static.less": {"sv": "En statisk studie av den svåraste timmen skulle tillåta {static}; timstudien ger {more} % mindre, "
                                 "eftersom den prövar varje timme och inte bara den antagna.",
                           "en": "A static study of the hardest hour would allow {static}; the hourly study gives {more} % less, "
                                 "as it tries every hour and not only the one assumed."},
    "np.ans.static.same": {"sv": "En statisk studie av den svåraste timmen skulle tillåta {static}, nästan detsamma som timstudien.",
                           "en": "A static study of the hardest hour would allow {static}, almost the same as the hourly study."},
    "np.ans.none": {"sv": "Inget har sökts i den här studien.", "en": "Nothing was asked for in this study."},
    "np.h.verification": {"sv": "Kontroller", "en": "Checks"},
    "np.ver.checked": {"sv": "{side}: timmar kontrollerade med lastflöde", "en": "{side}: hours checked with the power flow"},
    "np.ver.checked.value": {"sv": "{n} h under {y} väderår", "en": "{n} h in {y} weather years"},
    "np.ver.every": {"sv": "alla som filtret behåller", "en": "all the screen keeps"},
    "np.ver.after": {"sv": "{side}: timmar över en gräns med villkoren", "en": "{side}: hours above a limit with the conditions"},
    "np.ver.searched": {"sv": "{side}: begränsade timmar sökta uppåt", "en": "{side}: hours held back searched upwards"},
    "np.ver.searched.value": {"sv": "{n} h ({freed} rymdes helt), {k} halveringar", "en": "{n} h ({freed} fitted in full), {k} halvings"},
    "np.ver.searched.limit": {"sv": "nätets eget utrymme", "en": "the grid's own room"},
    "np.ver.baseline": {"sv": "{side}: {h} timmar bryter nätet redan en gräns utan anslutningen; där får den inget.",
                        "en": "{side}: in {h} hours the grid already breaks a limit without the connection; there it gets nothing."},
    "np.h.identity": {"sv": "Studiens identitet", "en": "The study"},
    "np.id.number": {"sv": "Studienummer", "en": "Study no."},
    "np.id.project": {"sv": "Projekt", "en": "Project"},
    "np.id.situation": {"sv": "Nätläget den möter", "en": "The grid it meets"},
    "np.h.reading": {"sv": "Hur siffrorna ska läsas", "en": "How to read the figures"},
    "np.reading": {
        "sv": "Fast betyder att anslutningen ryms i varje timme av väderserien utan att någon gräns bryts som nätet inte redan "
              "bryter. Med villkor betyder att nätbolaget begränsar anslutningen de timmar nätet saknar utrymme; siffrorna anger "
              "hur många timmar och hur mycket energi. De förutsätter att utrymmet varje timme är känt i förväg (perfekt "
              "prognos): avsnittet om marginal visar vad en prognosmarginal kostar. Det sämsta året av tio är den 90:e "
              "percentilen av väderåren.",
        "en": "Firm means the connection fits in every hour of the weather record without breaking a limit the grid does not "
              "already break. With conditions means the grid company limits it in the hours the grid has no room for it; the "
              "figures say how many hours and how much energy. They assume each hour's room is known in advance (perfect "
              "foresight): the section on a margin shows what a forecast's margin costs. The worst year in ten is the 90th "
              "percentile of the weather years."},

    # 2 the connection and the grid
    "np.h.connection": {"sv": "2. Anslutningen och nätet", "en": "2. The connection and the grid"},
    "np.h.asked": {"sv": "Det som söks", "en": "What is asked for"},
    "np.c.place": {"sv": "Anslutningspunkt", "en": "Connection point"},
    "np.c.feeder": {"sv": "Utgående ledning", "en": "Feeder"},
    "np.c.distance": {"sv": "Avstånd från stationen längs nätet", "en": "Distance from the substation along the network"},
    "np.c.voltage": {"sv": "Nominell spänning", "en": "Nominal voltage"},
    "np.c.service": {"sv": "Ny anslutningskabel", "en": "New service cable"},
    "np.c.fuse": {"sv": "Huvudsäkring eller skydd", "en": "Main fuse or protection"},
    "np.c.fuse.value": {"sv": "{a} A, {kva}", "en": "{a} A, {kva}"},
    "np.c.export": {"sv": "Export som söks", "en": "Export asked for"},
    "np.c.export.solar": {"sv": "{kw} AC solel, riktning {az}°, lutning {tilt}°, DC/AC {dcac}",
                          "en": "{kw} AC of solar, facing {az}°, tilt {tilt}°, DC/AC {dcac}"},
    "np.c.export.flat": {"sv": "{kw} med full effekt i vilken timme som helst (batteri)",
                         "en": "{kw} at full power in any hour (a battery)"},
    "np.c.load": {"sv": "Ny last som söks", "en": "New load asked for"},
    "np.c.household": {"sv": "Hushåll", "en": "Household"},
    "np.c.household.value": {"sv": "{kwh} kWh/år", "en": "{kwh} kWh/yr"},
    "np.c.situation": {"sv": "Nätläget den möter", "en": "The grid it meets"},
    "np.c.band": {"sv": "Spänningen på matande sida, båda ändarna", "en": "The voltage of the supply, both ends"},
    "np.kind.cabinet": {"sv": "kabelskåp", "en": "cabinet"},
    "np.kind.junction": {"sv": "skarv", "en": "junction"},
    "np.kind.lv_busbar": {"sv": "stationens lågspänningsskena", "en": "the substation's LV busbar"},
    "np.kind.bus": {"sv": "nod", "en": "bus"},
    "np.kind.mv_bus": {"sv": "mellanspänningsnod", "en": "medium-voltage bus"},
    "np.h.route": {"sv": "Vägen till stationen", "en": "The way to the substation"},
    "np.route.substation": {"sv": "Station", "en": "Substation"},
    "np.route.point": {"sv": "Ny punkt", "en": "New point"},
    "np.route.trafo": {"sv": "Transformator {name}, {kva}", "en": "Transformer {name}, {kva}"},
    "np.route.caption": {"sv": "Från stationen (vänster) till den nya punkten (höger): varje sträcka med kabeltyp, längd och "
                               "märkeffekt vid gränsen; en sträcka som begränsar anslutningen är bred och orange, den nya "
                               "kabeln streckad.",
                         "en": "From the substation (left) to the new point (right): each section with its cable, length and "
                               "rating at its limit; a section that limits the connection is drawn wide in amber, the new cable "
                               "dashed."},
    "np.route.trafo.row": {"sv": "Transformatorn", "en": "The transformer"},
    "np.route.new": {"sv": "Den nya anslutningskabeln", "en": "The new service cable"},
    "np.route.section": {"sv": "Sträcka", "en": "Section"},
    "np.route.type": {"sv": "Typ", "en": "Type"},
    "np.route.length": {"sv": "Längd, m", "en": "Length, m"},
    "np.route.rating": {"sv": "Märkeffekt vid gränsen", "en": "Rating at its limit"},
    "np.route.limit": {"sv": "Gräns", "en": "Limit"},
    "np.route.limits": {"sv": "Begränsar, h/år", "en": "Limits it, h/yr"},
    "np.route.fuse": {"sv": "säkring {a} A", "en": "fuse {a} A"},
    "np.route.note": {"sv": "Märkeffekten är kabelns eller transformatorns skenbara effekt vid den tillåtna belastningen. "
                            "Spänningsgränserna gäller i varje anslutningspunkt i nätet, inte bara längs den här vägen.",
                      "en": "The rating is the cable's or the transformer's apparent power at the loading allowed. The voltage "
                            "limits hold at every connection point of the network, not only along this way."},
    "np.h.grid": {"sv": "Nätet", "en": "The grid"},
    "np.g.project": {"sv": "Projekt", "en": "Project"},
    "np.g.site": {"sv": "Plats", "en": "Site"},
    "np.g.customers": {"sv": "Befintliga anslutningspunkter", "en": "Existing connection points"},
    "np.g.trafo": {"sv": "Transformator", "en": "Transformer"},
    "np.g.data": {"sv": "Nätets uppgifter", "en": "The network's data"},
    "np.g.synthetic": {"sv": "Syntetiskt referensnät", "en": "A synthetic reference network"},
    "np.g.imported": {"sv": "Nätbolagets nätexport", "en": "The grid company's network export"},
    "np.g.reference": {"sv": "Byggt från OpenStreetMap; kablar och säkringar konstruerade",
                       "en": "Built from OpenStreetMap; cables and fuses designed"},
    "np.g.weather": {"sv": "Väder", "en": "Weather"},
    "np.g.weather.value": {"sv": "{span} ({n} år), SMHI STRÅNG vid {lat}, {lon}", "en": "{span} ({n} years), SMHI STRÅNG at {lat}, {lon}"},
    "np.g.prices": {"sv": "Spotpriser", "en": "Day-ahead prices"},
    "np.g.prices.value": {"sv": "elområde {zone}, {span}; medelvärdet tas över {central}",
                          "en": "bidding zone {zone}, {span}; the mean is taken over {central}"},
    "np.g.prices.none": {"sv": "inga priser för projektet", "en": "no prices for this project"},

    # 3 firm
    "np.h.firm": {"sv": "3. Det som ryms i varje timme", "en": "3. What fits in every hour"},
    "np.f.at": {"sv": "vid {v} pu", "en": "at {v} pu"},
    "np.f.prodHourly": {"sv": "Export, timstudie (varje timme)", "en": "Export, hourly study (every hour)"},
    "np.f.prodStatic": {"sv": "Export, statisk studie (sommarens svåraste timme)", "en": "Export, static study (summer's hardest hour)"},
    "np.f.consAlone": {"sv": "Last för sig, timstudie", "en": "Load on its own, hourly study"},
    "np.f.consWith": {"sv": "Last ovanpå hushållet, timstudie", "en": "Load on top of the household, hourly study"},
    "np.f.consStatic": {"sv": "Last för sig, statisk studie (vinterns topptimme)", "en": "Load on its own, static study (winter's peak hour)"},
    "np.f.consStaticWith": {"sv": "Last ovanpå hushållet, statisk studie", "en": "Load on top of the household, static study"},
    "np.f.binding": {"sv": "{side}: {firm} fast vid {mv} pu; {what}.", "en": "{side}: {firm} firm at {mv} pu; {what}."},
    "np.binding": {"sv": "lite mer skulle bryta {what} ({when})", "en": "a little more would break {what} ({when})"},
    "np.binding.none": {"sv": "ingen gräns nås upp till den största storlek som prövas",
                        "en": "no limit is met up to the largest size tried"},
    "np.lim.trafo_rev": {"sv": "transformatorns belastning i bakåtriktning, {v} %", "en": "the transformer's loading in reverse, {v} %"},
    "np.lim.over_v": {"sv": "den övre spänningsgränsen, {v} pu", "en": "the upper voltage limit, {v} pu"},
    "np.lim.line_rev": {"sv": "en kabels belastning, {v} %", "en": "a cable's loading, {v} %"},
    "np.lim.fuse_rev": {"sv": "en säkrings märkström, {v} %", "en": "a fuse's rating, {v} %"},
    "np.lim.trafo": {"sv": "transformatorns belastning, {v} %", "en": "the transformer's loading, {v} %"},
    "np.lim.under_v": {"sv": "den undre spänningsgränsen, {v} pu", "en": "the lower voltage limit, {v} pu"},
    "np.lim.line": {"sv": "en kabels belastning, {v} %", "en": "a cable's loading, {v} %"},
    "np.lim.fuse": {"sv": "en säkrings märkström, {v} %", "en": "a fuse's rating, {v} %"},
    "np.lim.ok_summer": {"sv": "ingen gräns", "en": "no limit"},
    "np.lim.ok_winter": {"sv": "ingen gräns", "en": "no limit"},
    "np.f.already.import": {"sv": "Nätet bryter redan en gräns för last under {h} timmar av {n} väderår utan anslutningen.",
                            "en": "The grid already breaks a limit on the load side in {h} hours of {n} weather years without the connection."},
    "np.f.already.export": {"sv": "Nätet bryter redan en gräns för export under {h} timmar av {n} väderår utan anslutningen.",
                            "en": "The grid already breaks a limit on the export side in {h} hours of {n} weather years without the connection."},
    "np.f.household": {"sv": "Hushållet ensamt bryter en gräns några timmar: ingen ny last ryms ovanpå det.",
                       "en": "The household alone breaks a limit in some hours: no new load fits on top of it."},
    "np.f.note": {"sv": "Exporten räknas i den ände av spänningsbandet som ger minst utrymme, lasten i den låga änden. "
                        "Varje siffra är kontrollerad i varje timme av väderserien med fullständig lastflödesberäkning; lite "
                        "mer bryter en gräns.",
                  "en": "Export counts at the end of the voltage band that leaves less room, load at the low end. Each figure "
                        "is checked in every hour of the weather record with a full power-flow calculation; a little more "
                        "breaks a limit."},

    # 4 with conditions
    "np.h.cond": {"sv": "{k}. Med villkor: {side}", "en": "{k}. With conditions: {side}"},
    "np.c.lead": {"sv": "Över den fasta storleken {firm} begränsas anslutningen de timmar nätet saknar utrymme. Varje sådan "
                        "timme av varje väderår har sökts uppåt till den största effekt som inte bryter någon gräns ({k} "
                        "halveringar, kontrollerade med lastflöde), för storlekar upp till {cap}. Nedan gäller allt den storlek "
                        "som söks, {asked}, om inte annat sägs.",
                  "en": "Above its firm size of {firm} the connection is held back in the hours the grid has no room for it. "
                        "Each such hour of every weather year was searched upwards to the largest power that breaks no limit "
                        "({k} halvings, each checked with the power flow), for sizes up to {cap}. Below, everything is for "
                        "the size asked, {asked}, unless it says otherwise."},
    "np.h.years": {"sv": "Väderår för väderår", "en": "Weather year by weather year"},
    "np.fig.median": {"sv": "median {v} %", "en": "median {v} %"},
    "np.fig.p90": {"sv": "1 år av 10: {v} %", "en": "1 year in 10: {v} %"},
    "np.fig.years.caption": {"sv": "Andel av energin som begränsas varje väderår{flat}.",
                             "en": "The share of its energy held back in each weather year{flat}."},
    "np.fig.flat": {"sv": ", om den gick med full effekt varje timme", "en": ", if it ran at full power in every hour"},
    "np.y.year": {"sv": "Väderår", "en": "Weather year"},
    "np.y.hours": {"sv": "Timmar", "en": "Hours"},
    "np.y.energy": {"sv": "Begränsad energi", "en": "Energy held back"},
    "np.y.share": {"sv": "Andel, %", "en": "Share, %"},
    "np.y.stop": {"sv": "Helt stoppad, h", "en": "Fully stopped, h"},
    "np.y.events": {"sv": "Tillfällen", "en": "Events"},
    "np.y.longest": {"sv": "Längst i följd, h", "en": "Longest run, h"},
    "np.y.days": {"sv": "Dagar", "en": "Days"},
    "np.y.median": {"sv": "Median", "en": "Median"},
    "np.y.p90": {"sv": "1 år av 10", "en": "1 year in 10"},
    "np.y.note": {"sv": "Andelen räknas på den energi anslutningen skulle leverera utan villkor, {wanted} ett medianår. "
                        "1 år av 10 är den 90:e percentilen av de {n} väderåren: {p90} % av energin.",
                  "en": "The share is of the energy the connection would deliver without conditions, {wanted} in a median "
                        "year. 1 year in 10 is the 90th percentile of the {n} weather years: {p90} % of its energy."},
    "np.h.when": {"sv": "När på året och dygnet", "en": "When in the year and the day"},
    "np.fig.when.caption": {"sv": "Andel av timmarna som begränsas, efter månad och timme på dygnet (UTC+1, alla väderår).",
                            "en": "The share of the hours held back, by month and hour of the day (UTC+1, all weather years)."},
    "np.m.month": {"sv": "Månad", "en": "Month"},
    "np.m.hours": {"sv": "Timmar, medel", "en": "Hours, mean"},
    "np.m.energy": {"sv": "Energi, medel", "en": "Energy, mean"},
    "np.m.max": {"sv": "Flest timmar ett år", "en": "Most hours in a year"},
    "np.h.depth": {"sv": "Hur djupt och hur länge", "en": "How deep and how long"},
    "np.d.depth": {"sv": "Hur mycket av effekten som begränsas", "en": "How much of its power is held back"},
    "np.d.hours": {"sv": "Timmar per år", "en": "Hours per year"},
    "np.d.d1": {"sv": "upp till 25 %", "en": "up to 25 %"},
    "np.d.d2": {"sv": "25–50 %", "en": "25–50 %"},
    "np.d.d3": {"sv": "50–75 %", "en": "50–75 %"},
    "np.d.d4": {"sv": "75 % till nästan allt", "en": "75 % to almost all"},
    "np.d.stop": {"sv": "allt (stoppad)", "en": "all of it (stopped)"},
    "np.e.length": {"sv": "Tillfällen i följd som varar", "en": "Runs of hours that last"},
    "np.e.count": {"sv": "Tillfällen per år", "en": "Events per year"},
    "np.e.e1": {"sv": "1 timme", "en": "1 hour"},
    "np.e.e2": {"sv": "2–3 timmar", "en": "2–3 hours"},
    "np.e.e3": {"sv": "4–6 timmar", "en": "4–6 hours"},
    "np.e.e4": {"sv": "7–12 timmar", "en": "7–12 hours"},
    "np.e.e5": {"sv": "13–24 timmar", "en": "13–24 hours"},
    "np.e.e6": {"sv": "mer än ett dygn", "en": "more than a day"},
    "np.d.note": {"sv": "Ett medianår: {ev} tillfällen, längst {long} timmar i följd (som mest {longmax}), {days} dagar med "
                        "någon begränsning och {stop} timmar helt stoppad.",
                  "en": "A median year: {ev} events, at most {long} hours in a row ({longmax} in the longest year), {days} "
                        "days with any limit, and {stop} hours fully stopped."},
    "np.h.causes": {"sv": "Vad som begränsar", "en": "What limits it"},
    "np.cause.limit": {"sv": "Gräns", "en": "Limit"},
    "np.cause.hours": {"sv": "Timmar per år", "en": "Hours per year"},
    "np.cause.share": {"sv": "Andel", "en": "Share"},
    "np.cause.trafo": {"sv": "transformatorn {name} ({kva}) vid {pct} % belastning",
                       "en": "the transformer {name} ({kva}) at {pct} % loading"},
    "np.cause.line": {"sv": "kabeln {name} ({type}, {m} m) vid {pct} % belastning",
                      "en": "the cable {name} ({type}, {m} m) at {pct} % loading"},
    "np.cause.fuse": {"sv": "säkringen på {name} ({a} A)", "en": "the fuse of {name} ({a} A)"},
    "np.cause.service": {"sv": "den nya anslutningskabeln ({type}) vid {pct} % belastning",
                         "en": "the new service cable ({type}) at {pct} % loading"},
    "np.cause.over_v": {"sv": "spänningen över {v} pu vid {where}", "en": "the voltage above {v} pu at {where}"},
    "np.cause.under_v": {"sv": "spänningen under {v} pu vid {where}", "en": "the voltage below {v} pu at {where}"},
    "np.cause.atPoint": {"sv": "den nya punkten", "en": "the new point"},
    "np.cause.nonconverged": {"sv": "ingen lösning av lastflödet", "en": "no power-flow solution"},
    "np.cause.unknown": {"sv": "en gräns som inte kunde pekas ut", "en": "a limit that could not be named"},
    "np.cause.note": {"sv": "Gränsen i varje begränsad timme är den som lite mer effekt bryter först. Att förstärka den "
                            "sträckan eller flytta anslutningspunkten är det som skulle ta bort begränsningen; nästa gräns "
                            "syns inte här.",
                      "en": "The limit of each hour held back is the one a little more power breaks first. Reinforcing that "
                            "section, or moving the connection point, is what would lift the limit; the next limit is not "
                            "shown here."},
    "np.h.sizes": {"sv": "Anslutningens storlek", "en": "The size of the connection"},
    "np.fig.size.x": {"sv": "Anslutningens storlek, {unit}", "en": "Size of the connection, {unit}"},
    "np.fig.size.y": {"sv": "Begränsad energi, %", "en": "Energy held back, %"},
    "np.fig.firm": {"sv": "fast", "en": "firm"},
    "np.fig.asked": {"sv": "söks", "en": "asked"},
    "np.fig.median.short": {"sv": "medianår", "en": "median year"},
    "np.fig.p90.short": {"sv": "1 år av 10", "en": "1 year in 10"},
    "np.fig.size.caption": {"sv": "Andel av energin som begränsas för varje storlek mellan den fasta och den största som prövas.",
                            "en": "The share of the energy held back for each size between the firm one and the largest tried."},
    "np.s.size": {"sv": "Storlek, {unit}", "en": "Size, {unit}"},
    "np.s.hours": {"sv": "Timmar, median", "en": "Hours, median"},
    "np.s.energy": {"sv": "Energi, median", "en": "Energy, median"},
    "np.s.share": {"sv": "Andel, median %", "en": "Share, median %"},
    "np.s.p90": {"sv": "Andel, 1 år av 10 %", "en": "Share, 1 year in 10 %"},
    "np.s.loss": {"sv": "Begränsad energi högst", "en": "Energy held back at most"},
    "np.s.median": {"sv": "Största storlek, medianår", "en": "Largest size, median year"},
    "np.s.worst": {"sv": "Största storlek, 1 år av 10", "en": "Largest size, 1 year in 10"},
    "np.s.note": {"sv": "* den storlek som söks. En mindre anslutning begränsas bara de timmar en större gör, och aldrig mer "
                        "än nätets utrymme lämnar; därför läses varje storlek upp till {cap} ur samma kontrollerade timmar.",
                  "en": "* the size asked. A smaller connection is held back only in the hours a larger one is, and never more "
                        "than the grid's room leaves it; so every size up to {cap} is read from the same checked hours."},
    "np.h.margin": {"sv": "Om nätbolaget håller en marginal", "en": "If the grid company keeps a margin"},
    "np.mg.margin": {"sv": "Marginal på utrymmet", "en": "Margin on the room"},
    "np.mg.share": {"sv": "Andel, median %", "en": "Share, median %"},
    "np.mg.p90": {"sv": "Andel, 1 år av 10 %", "en": "Share, 1 year in 10 %"},
    "np.mg.hours": {"sv": "Timmar, median", "en": "Hours, median"},
    "np.mg.note": {"sv": "Siffrorna ovan förutsätter att varje timmes utrymme är känt i förväg. Ett nätbolag som sätter "
                         "gränsen dagen före kan behöva hålla en del av utrymmet i reserv; tabellen visar storleken som söks "
                         "när varje timmes utrymme minskas med den andelen.",
                   "en": "The figures above assume each hour's room is known in advance. A grid company that sets the limit "
                         "the day before may keep part of the room in reserve; the table shows the size asked with each "
                         "hour's room cut by that share."},
    "np.h.prices": {"sv": "Priserna i de begränsade timmarna", "en": "The prices of the hours held back"},
    "np.p.solar": {"sv": "Till spotpris var den begränsade energin värd {v} kSEK per år i medel {years} (mellan {lo} och {hi} "
                         "kSEK under väderåren med priser), {share} % av värdet av allt anslutningen skulle leverera. Den "
                         "begränsade energin fick i medel {held} SEK/kWh mot {all} SEK/kWh för all energi.",
                   "en": "At day-ahead prices the energy held back was worth {v} kSEK a year on average over {years} (between "
                         "{lo} and {hi} kSEK in the weather years with prices), {share} % of the value of all the connection "
                         "would deliver. The energy held back fetched {held} SEK/kWh on average against {all} SEK/kWh for all "
                         "of it."},
    "np.p.trade.import": {"sv": "{share} % av de begränsade timmarna ligger bland dygnets {k} billigaste timmar, de timmar ett "
                                "batteri helst laddar (medel {years}). Den begränsade energin hade i medel priset {held} SEK/kWh "
                                "mot {all} SEK/kWh för alla timmar.",
                          "en": "{share} % of the hours held back are among the {k} cheapest hours of their day, the hours a "
                                "battery would rather charge in (mean of {years}). The energy held back had a mean price of "
                                "{held} SEK/kWh against {all} SEK/kWh over all hours."},
    "np.p.trade.export": {"sv": "{share} % av de begränsade timmarna ligger bland dygnets {k} dyraste timmar, de timmar ett "
                                "batteri helst laddar ur (medel {years}). Den begränsade energin hade i medel priset {held} "
                                "SEK/kWh mot {all} SEK/kWh för alla timmar.",
                          "en": "{share} % of the hours held back are among the {k} dearest hours of their day, the hours a "
                                "battery would rather discharge in (mean of {years}). The energy held back had a mean price of "
                                "{held} SEK/kWh against {all} SEK/kWh over all hours."},
    "np.p.year": {"sv": "Prisår", "en": "Price year"},
    "np.p.held": {"sv": "Begränsad energi", "en": "Energy held back"},
    "np.p.value": {"sv": "Värde, kSEK", "en": "Value, kSEK"},
    "np.p.priceHeld": {"sv": "Pris, begränsad, SEK/kWh", "en": "Price, held back, SEK/kWh"},
    "np.p.priceAll": {"sv": "Pris, all, SEK/kWh", "en": "Price, all, SEK/kWh"},
    "np.p.trade": {"sv": "I handelstimmarna", "en": "In the trading hours"},
    "np.p.note.solar": {"sv": "Spotpris i elområde {zone}, utan skatter, avgifter eller stöd; varje väderår med samma års "
                              "priser. Ett lägre pris i de begränsade timmarna betyder att begränsningen kostar mindre än "
                              "energin antyder.",
                        "en": "Day-ahead price of bidding zone {zone}, without taxes, fees or support; each weather year at the "
                              "same year's prices. A lower price in the hours held back means the limits cost less than the "
                              "energy suggests."},
    "np.p.note.trade": {"sv": "Spotpris i elområde {zone}; varje väderår med samma års priser. Ett batteri handlar inte varje "
                              "timme: det som spelar roll är om begränsningen träffar de {k} timmar om dygnet det helst skulle "
                              "använda. Värdet i kSEK är energin gånger priset och är inte batteriets förlorade intäkt.",
                        "en": "Day-ahead price of bidding zone {zone}; each weather year at the same year's prices. A battery "
                              "does not trade in every hour: what matters is whether the limits fall in the {k} hours a day it "
                              "would rather use. The value in kSEK is the energy times the price, not the battery's lost revenue."},
    "np.c.otherEnd": {"sv": "I den andra änden av spänningsbandet ({v} pu) begränsas {share} % av energin under {h} timmar ett "
                            "medianår; siffrorna ovan gäller {main} pu, den ände som ger minst fast utrymme.",
                      "en": "At the other end of the voltage band ({v} pu), {share} % of the energy is held back in {h} hours of a "
                            "median year; the figures above are at {main} pu, the end that leaves the least firm room."},

    # assumptions
    "np.h.assumptions": {"sv": "{k}. Antaganden och det som inte ingår", "en": "{k}. Assumptions, and what is left out"},
    "np.a.1": {"sv": "Perfekt prognos: varje timmes utrymme är känt i förväg. I drift sätts gränsen efter en prognos, och en "
                     "marginal kostar det som tabellen om marginal visar.",
               "en": "Perfect foresight: each hour's room is known in advance. In operation the limit is set from a forecast, "
                     "and a margin costs what the table on margins shows."},
    "np.a.2": {"sv": "Nätet som det är i studien: inga nya kunder, ingen ny produktion och inga förstärkningar under åren. Det "
                     "som ansluts senare kan ta av utrymmet.",
               "en": "The grid as it stands in the study: no new customers, no new generation and no reinforcement over the "
                     "years. What connects later can take some of the room."},
    "np.a.3": {"sv": "Väder från verkliga år; lasten i nätet från lastprofiler som anges i tabellen om uppgifternas ursprung.",
               "en": "Weather from real years; the grid's load from the load profiles named in the table of where the data "
                     "come from."},
    "np.a.4": {"sv": "En solanläggning följer vädret med de förluster som anges; ett batteri prövas med full effekt i varje "
                     "timme, det svåraste fallet, och dess verkliga drift använder färre timmar.",
               "en": "A solar plant follows the weather with the losses stated; a battery is tried at full power in every "
                     "hour, the hardest case, and its real operation uses fewer hours."},
    "np.a.5": {"sv": "Gränserna är planeringsgränserna i tabellen nedan; nätbolagets egna kan vara andra.",
               "en": "The limits are the planning limits in the table below; the grid company's own may differ."},
    "np.a.6": {"sv": "Ingår inte: avbrott och underhåll (N-1), nätet ovanför transformatorn, skydd och kortslutning, "
                     "elkvalitet (flimmer, övertoner), krav på reaktiv effekt, dynamisk stabilitet och avtalets villkor.",
               "en": "Left out: outages and maintenance (N-1), the grid above the transformer, protection and short circuit, "
                     "power quality (flicker, harmonics), reactive power requirements, dynamic stability and the terms of "
                     "the contract."},
    "np.a.7": {"sv": "Studien visar nätets fysiska utrymme. Vad nätbolaget erbjuder och på vilka villkor bestämmer nätbolaget.",
               "en": "The study shows the grid's physical room. What the grid company offers, and on what terms, is for it to "
                     "decide."},
    "np.h.criteria": {"sv": "Gränser och antaganden", "en": "Limits and assumptions"},
    "np.cr.thermal": {"sv": "Högsta belastning på kablar och transformator", "en": "Highest loading of cables and transformer"},
    "np.cr.loadpf": {"sv": "Lastens effektfaktor", "en": "Power factor of the load"},
    "np.cr.note": {"sv": "Värdena gällde när studien beräknades och sparades med den.",
                   "en": "The values held when the study was computed, and were kept with it."},

    # method
    "np.h.method": {"sv": "{k}. Metod och spårbarhet", "en": "{k}. Method and traceability"},
    "np.m.1": {"sv": "Den nya punkten läggs in i nätmodellen i slutet av en ny kabel från den valda noden, med sin egen last "
                     "och produktion timme för timme.",
               "en": "The new point is added to the network model at the end of a new cable from the chosen bus, with its own "
                     "load and generation hour by hour."},
    "np.m.2": {"sv": "Varje timme av väderserien löses med fullständig lastflödesberäkning i båda ändarna av spänningsbandet; "
                     "en timme räknas som bruten om anslutningen bryter en gräns som nätet utan den inte bryter, eller "
                     "förvärrar en som det redan bryter.",
               "en": "Every hour of the weather record is solved with a full power-flow calculation at both ends of the "
                     "voltage band; an hour counts as broken if the connection breaks a limit the grid without it does not "
                     "break, or deepens one it already breaks."},
    "np.m.3": {"sv": "Den fasta storleken är den största som inte bryter någon timme; den söks och bekräftas på hela serien.",
               "en": "The firm size is the largest that breaks no hour; it is searched for and confirmed on the whole record."},
    "np.m.4": {"sv": "Med villkor: en linjär uppskattning av varje timmes utrymme prövas med lastflödet, sänks där den bryter "
                     "en gräns och söks uppåt där den var för låg, tills det största utrymme som håller är funnet.",
               "en": "With conditions: a linear estimate of each hour's room is tried with the power flow, lowered where it "
                     "breaks a limit and searched upwards where it was too low, until the largest room that holds is found."},
    "np.m.5": {"sv": "Lastflödesberäkningen är jämförd med pandapower, DIgSILENT PowerFactory och OpenDSS på referensnäten.",
               "en": "The power-flow calculation has been compared with pandapower, DIgSILENT PowerFactory and OpenDSS on the "
                     "reference networks."},
    "np.o.grid": {"sv": "Nätet", "en": "The network"},
    "np.o.grid.synthetic": {"sv": "Ett syntetiskt referensnät", "en": "A synthetic reference network"},
    "np.o.grid.real": {"sv": "Projektets nät", "en": "The project's network"},
    "np.o.load": {"sv": "Lasten i nätet", "en": "The grid's load"},
    "np.o.load.source": {"sv": "Projektets lastprofiler, timme för timme", "en": "The project's load profiles, hour by hour"},
    "np.o.point": {"sv": "Den nya anslutningen", "en": "The new connection"},
    "np.o.point.solar": {"sv": "pvlib med anläggningens riktning och lutning", "en": "pvlib with the plant's orientation and tilt"},
    "np.o.point.flat": {"sv": "Full effekt i varje timme", "en": "Full power in every hour"},
    "np.o.prices": {"sv": "Spotpriser", "en": "Day-ahead prices"},
    "np.o.prices.source": {"sv": "elområde {zone}: elprisetjustnu.se och ENTSO-E", "en": "bidding zone {zone}: elprisetjustnu.se and ENTSO-E"},
    "np.t.record": {"sv": "Studiens id", "en": "Study id"},
    "np.t.seal": {"sv": "Sigill", "en": "Seal"},
    "np.t.seal.value": {"sv": "rad {seq} i beviskedjan, kontrollsumman börjar {digest}",
                        "en": "line {seq} of the chain of evidence, its digest begins {digest}"},
    "np.t.hours": {"sv": "Timfil", "en": "Hourly file"},
    "np.t.note": {"sv": "Studien är sparad och förseglad som den beräknades; kontrollera med kapacitet seals verify. Timfilen "
                        "listar varje begränsad timme med effekten som skulle användas, utrymmet och gränsen.",
                  "en": "The study is kept and sealed as it was computed; verify with kapacitet seals verify. The hourly file "
                        "lists every hour held back with the power it would use, the room and the limit."},
    "np.t.unsealed": {"sv": "Studien är inte förseglad.", "en": "The study is not sealed."},
})


# A connection study's comparison of rules: who is held back first (engine/sharing.py, report/point.py)
W.update({
    "np.h.sharing": {"sv": "{k}. Vem begränsas först", "en": "{k}. Who is held back first"},
    "np.ans.shared": {
        "sv": "Siffrorna gäller när bara den här anslutningen begränsas, som först i kön. Bredvid en annan anslutning som "
              "vill ha samma utrymme ({others}) blir det {equal} % av energin med lika andelar och {last} % sist i kön "
              "(avsnitt {k}).",
        "en": "These figures hold back this connection alone, as first in line. Beside another connection that wants the "
              "same room ({others}) it would be {equal} % of its energy with equal shares and {last} % last in line "
              "(section {k})."},
    "np.sh.lead": {
        "sv": "Siffrorna hittills begränsar bara den här anslutningen: alla som anslutits före den behåller sitt. En annan "
              "villkorad anslutning som vill ha samma utrymme ändrar dem, och hur beror på nätbolagets regel. Här ställs en "
              "annan anslutning bredvid den ({others}), och de två regler som avtalen använder jämförs. Varje anslutning "
              "räknas med full effekt i varje timme, det svåraste fallet.",
        "en": "The figures so far hold back this connection alone: everyone connected before it keeps what they have. Another "
              "connection with conditions that wants the same room changes them, and how depends on the grid company's rule. "
              "Here another connection is set beside it ({others}), and the two rules that agreements use are compared. "
              "Every connection is taken at full use in every hour, its hardest case."},
    "np.sh.other": {"sv": "{label}, vid {place}", "en": "{label}, at {place}"},
    "np.sh.this": {"sv": "Den här anslutningen", "en": "This connection"},
    "np.sh.side": {"sv": "{side}, vid {mv} pu", "en": "{side}, at {mv} pu"},
    "np.sh.side.export": {"sv": "Export", "en": "Export"},
    "np.sh.side.import": {"sv": "Ny last (import)", "en": "New load (import)"},
    "np.sh.rule.first": {"sv": "Först i kön", "en": "First in line"},
    "np.sh.rule.equal": {"sv": "Lika andelar", "en": "Equal shares"},
    "np.sh.rule.last": {"sv": "Sist i kön", "en": "Last in line"},
    "np.sh.t.connection": {"sv": "Anslutning", "en": "Connection"},
    "np.sh.t.rule": {"sv": "Regel", "en": "Rule"},
    "np.sh.t.firm": {"sv": "Fast, varje timme", "en": "Firm, every hour"},
    "np.sh.t.hours": {"sv": "Timmar per år", "en": "Hours a year"},
    "np.sh.t.energy": {"sv": "Begränsad energi", "en": "Energy held back"},
    "np.sh.t.share": {"sv": "Av energin", "en": "Of its energy"},
    "np.sh.t.p90": {"sv": "Sämsta året av tio", "en": "Worst year in ten"},
    "np.sh.fig.caption": {"sv": "Andel av energin som varje anslutning begränsas ett medianår, efter regel.",
                          "en": "Share of its energy each connection is held back in a median year, by the rule."},
    "np.sh.range": {
        "sv": "Den här anslutningen begränsas {first} % av energin ett medianår om den är först i kön, {equal} % med lika "
              "andelar och {last} % om den är sist. Fast i varje timme är {ffirst}, {fequal} respektive {flast}.",
        "en": "This connection is held back {first} % of its energy in a median year if it is first in line, {equal} % with "
              "equal shares and {last} % if it is last. What is firm in every hour is {ffirst}, {fequal} and {flast}."},
    "np.sh.h.together": {"sv": "Tillsammans", "en": "Together"},
    "np.sh.tot.rule": {"sv": "Regel och ordning", "en": "Rule and order"},
    "np.sh.tot.energy": {"sv": "Begränsat tillsammans, medianår", "en": "Held back together, median year"},
    "np.sh.tot.share": {"sv": "Av det de skulle använda", "en": "Of what they would use"},
    "np.sh.order": {"sv": "Ankomstordning: {order}", "en": "Order of arrival: {order}"},
    "np.sh.then": {"sv": ", sedan ", "en": ", then "},
    "np.sh.total.same": {
        "sv": "Tillsammans begränsas anslutningarna ungefär lika mycket med varje regel: här avgör regeln vem som begränsas, "
              "inte hur mycket.",
        "en": "Together the connections are held back about the same under every rule: here the rule decides who is held "
              "back, not how much."},
    "np.sh.total.differs": {
        "sv": "Tillsammans begränsas de mellan {lo} och {hi} ett medianår, beroende på regel och ordning: en kilowatt som "
              "begränsas hos en anslutning frigör mer utrymme än hos en annan, så här avgör regeln också hur mycket som "
              "begränsas.",
        "en": "Together they are held back between {lo} and {hi} in a median year, by the rule and the order: a kilowatt held "
              "back at one connection frees more room than at another, so here the rule also decides how much is held back."},
    "np.sh.ver": {"sv": "{rule}: timmar sämre än nätet utan anslutningarna",
                  "en": "{rule}: hours worse than the grid without the connections"},
    "np.sh.ver.value": {"sv": "{bad} h av {n} kontrollerade", "en": "{bad} h of {n} checked"},
    "np.sh.note.order": {
        "sv": "Nyast först: varje anslutning får det utrymme nätet lämnar när de tidigare använder sitt. Först i kön är "
              "anslutningens egen studie på nätet med de andras kablar på plats, och kan därför skilja sig något från avsnitt 1. "
              "Sist i kön får det som blir över: ingenting, de timmar en tidigare redan begränsas av samma gräns.",
        "en": "Newest first: each connection takes the room the grid leaves it with the earlier ones using theirs. First in "
              "line is the connection's own study on the network with the others' cables in place, which is why it can differ "
              "a little from section 1. Last in line gets what is left: nothing, in an hour an earlier one is already held "
              "back by the same limit."},
    "np.sh.note.equal": {
        "sv": "Lika andelar: en timme utan utrymme för alla behåller varje anslutning samma andel av det den skulle använda, "
              "den största andel som inte bryter någon gräns. Det är inte samma antal {unit}, och det är inte den regel som "
              "begränsar minst energi: den begränsar också en anslutning som knappt påverkar gränsen.",
        "en": "Equal shares: in an hour without room for all, each connection keeps the same share of what it would use, the "
              "largest share that breaks no limit. It is not the same number of {unit}, and it is not the rule that holds back "
              "the least energy: it also cuts a connection that hardly moves the limit."},
    "np.sh.note.firm": {
        "sv": "Fast i varje timme är det en regel lämnar i väderseriens svåraste timme. Med lika andelar är det en andel av "
              "hela storleken, och därför lägre än anslutningens fasta storlek på egen hand.",
        "en": "Firm in every hour is what a rule leaves in the hardest hour of the weather record. With equal shares that is "
              "a share of the whole size, so it is below the firm size of the connection alone."},
    "np.sh.note.full": {
        "sv": "Även den andra anslutningen räknas med full effekt i varje timme. En som bara går vissa timmar, eller under sin "
              "storlek, lämnar mer utrymme än så. Vilken regel nätbolaget har, och vem som står före i kön, avgör nätbolaget.",
        "en": "The other connection is at full use in every hour too. One that runs only some hours, or below its size, "
              "leaves more room than this. Which rule the grid company has, and who is ahead in its queue, is for the grid "
              "company to say."},
    "np.sh.none": {
        "sv": "{side}: varje anslutnings sökta storlek ryms i varje timme av väderserien med båda reglerna. Inget begränsas.",
        "en": "{side}: every connection's size asked fits in every hour of the weather record under either rule. Nothing "
              "is held back."},
    "np.sh.smaller": {
        "sv": "{label} begränsas inte någon timme vid den sökta storleken, men en mindre storlek kan begränsas: här är mer "
              "inte alltid sämre för nätet.",
        "en": "{label} is held back in no hour at the size asked, but a smaller size may be: here more is not always worse "
              "for the grid."},
    "np.m.share": {
        "sv": "Vem som begränsas först: nätet har varje anslutnings kabel byggd. En plats i kön är en anslutningsstudie på det "
              "nät de tidigare har lämnat. Den lika andelen är ett tal per timme, sökt genom halvering från noll, där varje "
              "steg kontrolleras med lastflödet. Varje regels utfall löses sedan en gång till i sin helhet mot nätet utan "
              "anslutningarna.",
        "en": "Who is held back first: the network has every connection's cable built. A place in the queue is a connection "
              "study on the grid the earlier ones have left. The equal share is one number an hour, searched by halving from "
              "nothing used, each step checked with the power flow. Each rule's outcome is then solved once more as a whole "
              "against the grid without the connections."},
})


# The engine's codes a report may print, each to the key of its words: nothing of these reaches a
# page as the code itself (finding U5 of the review of 8-12-2026: "voltage", "not_validated").
CODES = {
    "trafo": "limits.trafo", "line": "limits.line", "voltage": "limits.voltage",
    "min_daytime_summer": "rule.min_daytime_summer", "no_load": "rule.no_load",
    "fixed_per_customer": "rule.fixed_per_customer",
    "static_convention": "cons.static_convention", "static_velander": "cons.static_velander",
    "night_start": "cons.night_start",
    "on_arrival": "cons.on_arrival", "night_spread": "cons.night_spread",
    "cable": "limit.cable", "transformer": "limit.transformer", "nonconverged": "limit.nonconverged",
    "candidates": "limit.candidates", "not_validated": "val.not_validated", "not_measured": "val.not_measured",
    "no_criterion": "val.no_criterion", "within": "val.within", "outside": "val.outside",
}


def code(lang: str, group: str, value) -> str:
    """A code of the engine (a binding limit, a validation status) in words: `group` is "limit" or
    "val". A value there is no word for is given as an en dash, never as the code itself."""
    key = f"{group}.{value}"
    return W[key][lang] if key in W else "–"


def t(lang: str, key: str, **values) -> str:
    """The text of `key` in `lang` ("sv" or "en"), with its placeholders filled."""
    if lang not in LANGUAGES:
        raise ValueError(f"the report is written in {' or '.join(LANGUAGES)}, not {lang!r}")
    return W[key][lang].format(**values)
