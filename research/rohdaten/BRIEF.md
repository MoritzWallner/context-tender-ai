# Research brief (shared by all research agents)

## Context
Our client is AlpX, an Austrian startup. It helps companies find tenders (Ausschreibungen) and helps buyers who look for suppliers to be matched with them.
We are building an Excel overview of large companies in Germany (DE) and Austria (AT) that run their own PRIVATE supplier / tender portals
(Lieferantenportal, Einkaufsportal, Bieterportal, Nachunternehmerportal, e-Sourcing on SAP Ariba / Coupa / SupplyOn / Jaggaer etc.).
For each company we must find out whether a third-party company like AlpX could legitimately get at the tender data:
public API? tenders visible without login? what do the terms of use say? alternative channels (e-mail, partnership, RSS, newsletter, public notices on TED because the company is a Sektorenauftraggeber, etc.)?

## Hard rules
- Only use WebSearch (mode "standard"; use "extended" only if standard returns nothing useful). WebFetch / curl are BLOCKED in this
  environment (DNS/proxy) - do not try them. The WebSearch result summaries reflect page content; use them as your evidence.
- Do NOT register, log in, submit forms, or contact anyone. Read-only research.
- Contacts: only generic functional addresses or contact-form URLs (e.g. einkauf@firma.de, procurement page). NO names of individual people.
- Do not invent facts. If something cannot be confirmed, write "unklar" and say so in "anmerkungen". Lower "konfidenz".
- Be efficient: batch knowledge per company into 1-3 searches (e.g. "<Firma> Lieferantenportal", "<Firma> supplier portal registration SAP Ariba",
  "<Firma> Einkauf Ausschreibungen Lieferanten Nutzungsbedingungen"). Typical: ~2 searches per company.

## Output
Write a JSON array (UTF-8, valid JSON, double quotes) to the file path given in your task, one object per company (or per business unit
if a unit has its own separate portal). Use EXACTLY these keys (German values):

{
 "land": "DE" | "AT",
 "branche": "e.g. Automobil (OEM), Automobilzulieferer, Bau, Baustoffe, Immobilien, Energie, Netzbetreiber, Bahn/Verkehr, Telekom, Logistik, Luftfahrt, Chemie, Pharma, Maschinenbau, Elektro/Tech, Stahl/Metall, Rüstung, Handel, Konsumgüter, Finanz",
 "unternehmen": "company name",
 "konzern": "parent group or '' ",
 "umsatz_mrd_eur": number or null  (latest approx. annual revenue in bn EUR, rounded to 1 decimal),
 "portal_name": "official name of the supplier/tender portal",
 "portal_url": "best URL of the portal or of the purchasing page that links to it",
 "plattform": "underlying technology: SAP Ariba | SAP SRM | Coupa | SupplyOn | Jaggaer | Ivalua | Oracle | Onventis | Synertrade | GEP | Zycus | cosuno | RIB iTWO | Eigenentwicklung | unklar | ... (several allowed, separated by ' / ')",
 "weitere_portale": "other relevant portals/units/platforms of the same company ('' if none)",
 "ausschreibungen_ohne_login": "ja" | "teilweise" | "nein" | "unklar"   (are concrete open tenders / RFQs visible to the public without an account?),
 "sichtbarkeit_details": "what exactly is public (e.g. 'Liste offener Ausschreibungen mit Titel/Frist öffentlich, Unterlagen nur nach Login' or 'nur Registrierung, Ausschreibungen nur auf Einladung')",
 "registrierung": "Selbstregistrierung offen" | "nur auf Einladung" | "Selbstregistrierung + Freigabe/Präqualifizierung" | "unklar",
 "oeffentliche_api": "ja" | "nein" | "nur für angebundene Lieferanten (EDI/Integration)" | "unklar",
 "api_details": "what is known about APIs/EDI/cXML/feeds (e.g. 'Ariba Network cXML nur für bestehende Geschäftsbeziehung; keine öffentliche Tender-API')",
 "nutzungsbedingungen": "summary of relevant terms of use / confidentiality clauses if found (e.g. 'Vertraulichkeit der Anfrageunterlagen, Weitergabe an Dritte untersagt'); 'nicht gefunden' if none found",
 "nutzungsbedingungen_url": "URL or ''",
 "oeffentlicher_auftraggeber_oder_sektor": "ja" | "teilweise" | "nein"   (is the company or parts of it bound by public procurement law, e.g. as Sektorenauftraggeber in energy, water, transport, postal, or state-owned -> must publish above-threshold tenders on TED / national platforms),
 "oeffentliche_bekanntmachungen": "where public notices appear, if any (TED, service.bund.de/oeffentlichevergabe.de, DTVP, Vergabemarktplatz NRW, ANKÖ, auftrag.at, USP, company website 'Ausschreibungen' page, ...) or ''",
 "alerts_rss_newsletter": "any RSS feed, e-mail alert, newsletter, public tender list, or '' ",
 "einkauf_kontakt": "generic e-mail or contact form URL of purchasing / supplier management, or ''",
 "alternative_zugangswege": "concrete other ways AlpX could get the data or the opportunities: e.g. 'Lieferant registriert sich selbst und leitet Einladungen an AlpX weiter (Mandat)', 'Kooperation/Datenlizenz mit Einkauf anfragen', 'öffentliche Bekanntmachungen via TED-API', 'Supplier Day / Lieferantentag', 'Initiativbewerbung per Formular', 'Vergabekalender auf Website' ...",
 "quellen": ["url1", "url2", ...]   (the URLs from search results that support the facts),
 "verifiziert": "ja" | "teilweise" | "nein"   (ja = portal + key facts confirmed by search results of official company pages),
 "konfidenz": "hoch" | "mittel" | "niedrig",
 "anmerkungen": "anything important (mergers, portal migration, separate portals per country, etc.)"
}

When finished, reply with ONLY a short summary (max 150 words): how many companies written, which ones you could not verify, and any
surprising finding (e.g. a company that DOES publish tenders publicly or HAS a public API). Do not paste the JSON into your reply.
