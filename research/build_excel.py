#!/usr/bin/env python3
"""Build the Lieferantenportale DE/AT workbook from the research JSON files."""
import json, glob, os, re, sys
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rohdaten")
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "Lieferantenportale_DE_AT.xlsx")
STAND = "11.12.2026"

OK, PART, NO, UNK = "✓", "◐", "✗", "?"

# ---------------------------------------------------------------- load
def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            txt = f.read()
        try:
            return json.loads(txt)
        except json.JSONDecodeError:
            # tolerate trailing junk / code fences
            m = re.search(r"\[.*\]", txt, re.S)
            return json.loads(m.group(0)) if m else []
    except Exception as e:  # noqa
        print("WARN could not load", path, e, file=sys.stderr)
        return []

companies, platforms = [], []
for p in sorted(glob.glob(os.path.join(RES, "0*.json"))):
    rows = load(p)
    print(os.path.basename(p), len(rows), file=sys.stderr)
    companies.extend(rows)
platforms = load(os.path.join(RES, "10_plattformen.json"))
print("plattformen", len(platforms), file=sys.stderr)

def s(v):
    if v is None:
        return ""
    if isinstance(v, list):
        return "\n".join(str(x) for x in v if x)
    return str(v).strip()

def low(v):
    return s(v).lower()

# de-duplicate (land + name)
seen, uniq = set(), []
for c in companies:
    key = (low(c.get("land")), re.sub(r"[^a-z0-9]", "", low(c.get("unternehmen"))))
    if not key[1] or key in seen:
        continue
    if "kein auftraggeber" in low(c.get("unternehmen")):  # platforms belong on the Plattformen sheet
        continue
    seen.add(key)
    uniq.append(c)
companies = uniq

# ---------------------------------------------------------------- symbol rules
def sym_jtn(v):
    v = low(v)
    if v.startswith("ja"):
        return OK
    if v.startswith("teil"):
        return PART
    if v.startswith("nein"):
        return NO
    return UNK

def sym_api(v):
    v = low(v)
    if v.startswith("ja"):
        return OK
    if v.startswith("nur") or "angebunden" in v or "edi" in v:
        return PART
    if v.startswith("nein"):
        return NO
    return UNK

def sym_mandat(reg):
    r = low(reg)
    if "offen" in r and "freigabe" not in r and "präqual" not in r:
        return OK
    if "freigabe" in r or "präqual" in r or "einladung" in r or "selbstregistrierung" in r:
        return PART
    return UNK

def sym_nonempty(v):
    t = low(v)
    if not t or t.startswith(("kein", "nein", "unklar", "nicht", "-", "n/a")):
        return NO
    return OK

def sym_kontakt(v):
    t = low(v)
    if "@" in t or "http" in t or "formular" in t or "www." in t:
        return OK
    return PART  # nur allgemeiner Kontakt / Netzwerk / LinkedIn


def abruf(c):
    login, api, sek = sym_jtn(c.get("ausschreibungen_ohne_login")), sym_api(c.get("oeffentliche_api")), sym_jtn(c.get("oeffentlicher_auftraggeber_oder_sektor"))
    if api == OK:
        return OK
    if login in (OK, PART) or sek in (OK, PART):
        return PART
    return NO

def begruendung(c):
    login = sym_jtn(c.get("ausschreibungen_ohne_login"))
    sek = sym_jtn(c.get("oeffentlicher_auftraggeber_oder_sektor"))
    api = sym_api(c.get("oeffentliche_api"))
    parts = []
    if api == OK:
        parts.append("Öffentliche API vorhanden – Nutzung im Rahmen der API-Bedingungen zulässig (Bedingungen prüfen).")
    if login == OK:
        parts.append("Ausschreibungsliste öffentlich ohne Login: Lesen, Verlinken und Benachrichtigen ist grds. zulässig, solange keine technische Sperre umgangen wird (BGH I ZR 224/12). Systematisches Kopieren begrenzt durch Datenbankschutz (§ 87b UrhG DE / § 76d UrhG AT) und TDM-Nutzungsvorbehalt (§ 44b UrhG / § 42h Abs 6 UrhG) – robots.txt/AGB respektieren, nur Metadaten + Link.")
    elif login == PART:
        parts.append("Teilweise öffentlich sichtbar: nur die öffentlichen Metadaten dürfen beobachtet/verlinkt werden; alles hinter Login nur mit Zustimmung.")
    if sek == OK:
        parts.append("Öffentlicher bzw. Sektorenauftraggeber: Vergaben über EU-Schwelle müssen auf TED (CC BY 4.0, offene API) bzw. nationalen Plattformen bekanntgemacht werden → diese Teilmenge ist frei nutzbar.")
    elif sek == PART:
        parts.append("Teilweise Sektorenauftraggeber (z. B. Netz-/Energie-/Verkehrstöchter): deren oberschwellige Vergaben erscheinen auf TED → frei nutzbar; private Konzern-Anfragen nicht.")
    if login in (NO, UNK) and api != OK:
        prefix = ("Öffentliche Sichtbarkeit noch nicht geprüft. Für die Bewertung gilt der Normalfall großer Konzerne: "
                  if login == UNK else "")
        parts.append(prefix + "Private RFQs liegen hinter Login/Einladung. Mit Registrierung gelten die Portal-Nutzungsbedingungen als Vertrag (automatisierter Zugriff/Weitergabe i. d. R. untersagt), Anfrageunterlagen sind vertraulich (GeschGehG DE / §§ 26a ff. UWG AT). Login mit fremden Zugangsdaten ohne Erlaubnis des Betreibers: AGB-Verstoß, strafrechtliches Risiko (§ 202a StGB DE; § 118a StGB AT bei Überwindung einer Sicherheitsvorkehrung). → Nur mit Zustimmung (Kooperation/Datenlizenz) oder als Dienstleister im Auftrag eines registrierten Lieferanten.")
    return "\n".join(parts)

def empfehlung(c):
    login = sym_jtn(c.get("ausschreibungen_ohne_login"))
    sek = sym_jtn(c.get("oeffentlicher_auftraggeber_oder_sektor"))
    mand = sym_mandat(c.get("registrierung"))
    steps = []
    if sek in (OK, PART):
        steps.append("1) Öffentliche Bekanntmachungen automatisch über TED-API / oeffentlichevergabe.de bzw. data.gv.at-Kerndaten abrufen")
    if login in (OK, PART):
        steps.append(f"{len(steps)+1}) Öffentliche Ausschreibungsliste beobachten (nur Titel/Frist/Link, mit Quellenverweis; vorab schriftliches OK einholen)")
    if mand == OK:
        steps.append(f"{len(steps)+1}) Kunden (Lieferanten) selbst registrieren lassen – AlpX wertet weitergeleitete Einladungen im Auftrag aus (Mandat + NDA)")
    elif mand == PART:
        steps.append(f"{len(steps)+1}) Nur für Kunden, die dort bereits freigegebene Lieferanten sind: Einladungen per Mandat weiterleiten lassen")
    steps.append(f"{len(steps)+1}) Einkauf/Lieferantenmanagement direkt um Kooperation bitten (AlpX als zusätzlicher Kanal zur Lieferantensuche, Datenfeed/Datenlizenz)")
    return "\n".join(steps)

# ---------------------------------------------------------------- styles
FONT = "Arial"
f_base = Font(name=FONT, size=10)
f_bold = Font(name=FONT, size=10, bold=True)
f_head = Font(name=FONT, size=10, bold=True, color="FFFFFF")
f_title = Font(name=FONT, size=16, bold=True, color="1F3864")
f_sub = Font(name=FONT, size=10, italic=True, color="595959")
f_link = Font(name=FONT, size=10, color="0563C1", underline="single")
f_sym = Font(name=FONT, size=12, bold=True)
fill_head = PatternFill("solid", fgColor="1F3864")
fill_group = PatternFill("solid", fgColor="D9E1F2")
fill_ok = PatternFill("solid", fgColor="C6EFCE")
fill_part = PatternFill("solid", fgColor="FFEB9C")
fill_no = PatternFill("solid", fgColor="FFC7CE")
fill_unk = PatternFill("solid", fgColor="E7E6E6")
thin = Side(style="thin", color="BFBFBF")
border = Border(left=thin, right=thin, top=thin, bottom=thin)
wrap_top = Alignment(wrap_text=True, vertical="top")
center = Alignment(horizontal="center", vertical="top", wrap_text=True)

def add_symbol_cf(ws, rng):
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{OK}"'], fill=fill_ok, font=Font(name=FONT, bold=True, color="006100")))
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{PART}"'], fill=fill_part, font=Font(name=FONT, bold=True, color="9C5700")))
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{NO}"'], fill=fill_no, font=Font(name=FONT, bold=True, color="9C0006")))
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{UNK}"'], fill=fill_unk, font=Font(name=FONT, bold=True, color="595959")))

def header_row(ws, row, headers, widths):
    for i, (h, w) in enumerate(zip(headers, widths), start=1):
        c = ws.cell(row=row, column=i, value=h)
        c.font, c.fill, c.alignment, c.border = f_head, fill_head, Alignment(wrap_text=True, vertical="center", horizontal="center"), border
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[row].height = 58

wb = Workbook()

# ================================================================ MATRIX
ws = wb.active
ws.title = "Matrix"
cols = [
    ("Nr", 5), ("Land", 6), ("Branche", 16), ("Unternehmen", 26), ("Konzern", 16), ("Umsatz ca. (Mrd €)", 9),
    ("Portal (Name)", 24), ("Portal-URL", 30), ("Plattform / Technik", 16),
    ("Ausschreibungen ohne Login sichtbar", 11), ("Registrierung", 18), ("Öffentliche API", 10),
    ("Abruf durch AlpX OHNE Vereinbarung zulässig?", 13), ("Öffentl. Auftraggeber / Sektor (TED-Pflicht)", 12),
    ("Lieferanten-Mandat möglich?", 11), ("Kooperation per E-Mail/Kontakt anfragbar?", 12), ("RSS / Alert / öffentl. Liste", 10),
    ("Priorität für AlpX", 20), ("Empfohlener Zugangsweg", 48), ("Rechtliche Einordnung (Begründung)", 60),
    ("Sichtbarkeit – Details", 40), ("API – Details", 36), ("Nutzungsbedingungen (Auszug)", 40), ("Nutzungsbedingungen-URL", 28),
    ("Öffentliche Bekanntmachungen (wo)", 30), ("Alerts / RSS / Newsletter", 26), ("Kontakt Einkauf (generisch)", 28),
    ("Alternative Zugangswege (Details)", 44), ("Weitere Portale / Einheiten", 30), ("Verifiziert", 10), ("Konfidenz", 10),
    ("Anmerkungen", 40), ("Quellen", 50),
]
ws["A1"] = "Private Ausschreibungs- & Lieferantenportale großer Unternehmen in Deutschland und Österreich"
ws["A1"].font = f_title
ws["A2"] = (f"Stand {STAND} · Recherche über Websuche (öffentliche Seiten, keine Logins). "
            f"Legende: {OK} ja · {PART} teilweise/eingeschränkt · {NO} nein · {UNK} unklar. "
            "Spalten J–R = Raster, Bewertung in M ist eine rechtliche Ersteinschätzung, keine Rechtsberatung (siehe Blatt 'Rechtslage DE-AT').")
ws["A2"].font = f_sub
HR = 4
header_row(ws, HR, [c[0] for c in cols], [c[1] for c in cols])

def sort_key(c):
    land_order = {"DE": 0, "AT": 1}.get(s(c.get("land")).upper(), 2)
    try:
        u = -float(c.get("umsatz_mrd_eur") or 0)
    except (TypeError, ValueError):
        u = 0
    return (land_order, s(c.get("branche")), u, s(c.get("unternehmen")))

companies.sort(key=sort_key)
r = HR + 1
for i, c in enumerate(companies, start=1):
    umsatz = c.get("umsatz_mrd_eur")
    try:
        umsatz = float(umsatz) if umsatz not in (None, "", "null") else None
    except (TypeError, ValueError):
        umsatz = None
    row = [
        i, s(c.get("land")).upper(), s(c.get("branche")), s(c.get("unternehmen")), s(c.get("konzern")), umsatz,
        s(c.get("portal_name")), s(c.get("portal_url")), s(c.get("plattform")),
        sym_jtn(c.get("ausschreibungen_ohne_login")), s(c.get("registrierung")), sym_api(c.get("oeffentliche_api")),
        abruf(c), sym_jtn(c.get("oeffentlicher_auftraggeber_oder_sektor")),
        sym_mandat(c.get("registrierung")), sym_kontakt(c.get("einkauf_kontakt")),
        sym_nonempty(c.get("alerts_rss_newsletter")),
        None,  # priority formula
        empfehlung(c), begruendung(c),
        s(c.get("sichtbarkeit_details")), s(c.get("api_details")), s(c.get("nutzungsbedingungen")), s(c.get("nutzungsbedingungen_url")),
        s(c.get("oeffentliche_bekanntmachungen")), s(c.get("alerts_rss_newsletter")), s(c.get("einkauf_kontakt")),
        s(c.get("alternative_zugangswege")), s(c.get("weitere_portale")), s(c.get("verifiziert")), s(c.get("konfidenz")),
        s(c.get("anmerkungen")), s(c.get("quellen")),
    ]
    for j, v in enumerate(row, start=1):
        cell = ws.cell(row=r, column=j, value=v)
        cell.font, cell.alignment, cell.border = f_base, wrap_top, border
    # priority formula: J=login, L=api, N=sektor, O=mandat
    ws.cell(row=r, column=18, value=(
        f'=IF(OR(L{r}="{OK}",J{r}="{OK}",N{r}="{OK}"),"A – öffentliche Daten sofort nutzbar",'
        f'IF(OR(J{r}="{PART}",N{r}="{PART}"),"B – teilweise öffentlich + Kooperation",'
        f'IF(O{r}="{OK}","C – über Lieferanten-Mandat / Kooperation","D – nur über Kooperation")))'))
    ws.cell(row=r, column=18).font = f_bold
    for j in (1, 2, 6, 10, 12, 13, 14, 15, 16, 17, 30, 31):
        ws.cell(row=r, column=j).alignment = center
    for j in (10, 12, 13, 14, 15, 16, 17):
        ws.cell(row=r, column=j).font = f_sym
    ws.cell(row=r, column=6).number_format = '0.0;-0.0;"–"'
    url = s(c.get("portal_url"))
    if url.startswith("http"):
        ws.cell(row=r, column=8).hyperlink = url
        ws.cell(row=r, column=8).font = f_link
    tou = s(c.get("nutzungsbedingungen_url"))
    if tou.startswith("http"):
        ws.cell(row=r, column=24).hyperlink = tou
        ws.cell(row=r, column=24).font = f_link
    ws.row_dimensions[r].height = 150
    r += 1
last = r - 1
if last >= HR + 1:
    add_symbol_cf(ws, f"J{HR+1}:Q{last}")
    ws.conditional_formatting.add(f"R{HR+1}:R{last}", FormulaRule(formula=[f'LEFT(R{HR+1},1)="A"'], fill=fill_ok))
    ws.conditional_formatting.add(f"R{HR+1}:R{last}", FormulaRule(formula=[f'LEFT(R{HR+1},1)="B"'], fill=fill_part))
    ws.conditional_formatting.add(f"R{HR+1}:R{last}", FormulaRule(formula=[f'LEFT(R{HR+1},1)="D"'], fill=fill_no))
    ws.conditional_formatting.add(f"AD{HR+1}:AD{last}", FormulaRule(formula=[f'LEFT(AD{HR+1},4)="nein"'], fill=fill_no))
    dv = DataValidation(type="list", formula1=f'"{OK},{PART},{NO},{UNK}"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"J{HR+1}:Q{last}")
ws.freeze_panes = ws.cell(row=HR + 1, column=5)
ws.auto_filter.ref = f"A{HR}:{get_column_letter(len(cols))}{max(last, HR+1)}"
MATRIX_LAST = max(last, HR + 1)

# ================================================================ PLATTFORMEN
wp = wb.create_sheet("Plattformen")
pcols = [("Plattform", 24), ("Kategorie", 20), ("Anbieter-Land", 9), ("Genutzt von (Beispiele)", 34),
         ("Öffentlich durchsuchbare Ausschreibungen", 12), ("Öffentliche API", 10), ("Drittzugriff erlaubt?", 12),
         ("Sichtbarkeit – Details", 40), ("API – Details", 44), ("Nutzungsbedingungen (Auszug)", 44), ("Nutzungsbedingungen-URL", 28),
         ("Partner-/Lizenzprogramm", 36), ("Kontakt", 28), ("Einschätzung für AlpX", 50), ("Konfidenz", 10), ("Quellen", 50)]
wp["A1"] = "Plattformen hinter den Portalen · öffentliche Datenquellen · Aggregatoren"
wp["A1"].font = f_title
wp["A2"] = f"Viele Konzerne nutzen dieselbe Technik (SAP Ariba, SupplyOn, Coupa …) – deren Regeln gelten dann für alle Kunden der Plattform. Legende wie Matrix."
wp["A2"].font = f_sub
header_row(wp, 4, [c[0] for c in pcols], [c[1] for c in pcols])

def sym_dritt(v):
    v = low(v)
    if v.startswith("ja"):
        return OK
    if v.startswith("nur") or "vertrag" in v or "partner" in v:
        return PART
    if v.startswith("nein"):
        return NO
    return UNK

cat_order = {"Öffentliche Datenquelle": 0, "Private E-Sourcing-Plattform": 1, "Bau-Nachunternehmerplattform": 2, "Kommerzieller Aggregator": 3}
platforms.sort(key=lambda p: (cat_order.get(s(p.get("kategorie")), 9), s(p.get("plattform"))))
pr = 5
for p in platforms:
    row = [s(p.get("plattform")), s(p.get("kategorie")), s(p.get("anbieter_land")), s(p.get("genutzt_von")),
           sym_jtn(p.get("oeffentlich_durchsuchbare_ausschreibungen")), sym_api(p.get("oeffentliche_api")) if not low(p.get("oeffentliche_api")).startswith("nur") else PART,
           sym_dritt(p.get("drittzugriff_erlaubt")),
           s(p.get("details_sichtbarkeit")), s(p.get("api_details")), s(p.get("nutzungsbedingungen")), s(p.get("nutzungsbedingungen_url")),
           s(p.get("partnerprogramm")), s(p.get("kontakt")), s(p.get("einschaetzung_fuer_alpx")), s(p.get("konfidenz")), s(p.get("quellen"))]
    for j, v in enumerate(row, start=1):
        cell = wp.cell(row=pr, column=j, value=v)
        cell.font, cell.alignment, cell.border = f_base, wrap_top, border
    for j in (3, 5, 6, 7, 15):
        wp.cell(row=pr, column=j).alignment = center
    for j in (5, 6, 7):
        wp.cell(row=pr, column=j).font = f_sym
    for j in (11, 13):
        u = s(wp.cell(row=pr, column=j).value)
        if u.startswith("http"):
            wp.cell(row=pr, column=j).hyperlink = u
            wp.cell(row=pr, column=j).font = f_link
    wp.row_dimensions[pr].height = 140
    pr += 1
if pr > 5:
    add_symbol_cf(wp, f"E5:G{pr-1}")
wp.freeze_panes = "B5"
wp.auto_filter.ref = f"A4:{get_column_letter(len(pcols))}{max(pr-1,5)}"

# ================================================================ RECHTSLAGE
wl = wb.create_sheet("Rechtslage DE-AT")
wl["A1"] = "Darf AlpX als privates Unternehmen Ausschreibungsdaten abrufen? – Rechtliche Ersteinschätzung DE / AT"
wl["A1"].font = f_title
wl["A2"] = ("Keine Rechtsberatung. Vor Produktivbetrieb von einer auf IT-/Vergaberecht spezialisierten Kanzlei (DE + AT) prüfen lassen. "
            "Rechtsprechung zu Scraping in AT ist dünn – in AT keine einschlägige OGH-Entscheidung zu Screen Scraping gefunden.")
wl["A2"].font = f_sub
lcols = [("Szenario / Thema", 30), ("Ampel", 8), ("Deutschland", 60), ("Österreich", 60), ("Konsequenz für AlpX", 55), ("Quellen / Normen", 45)]
header_row(wl, 4, [c[0] for c in lcols], [c[1] for c in lcols])
legal = [
    ("1. Öffentliche Bekanntmachungen (TED, nationale Plattformen)", OK,
     "Öffentliche Auftraggeber und Sektorenauftraggeber (Energie, Wasser, Verkehr, Post – GWB §§ 98–100, SektVO) müssen Vergaben oberhalb der EU-Schwellenwerte EU-weit auf TED bekanntmachen; national zusätzlich über Bekanntmachungsservice / oeffentlichevergabe.de (Datenservice Öffentlicher Einkauf).",
     "BVergG 2018: Oberschwellenvergaben auf TED; Kerndaten-Bekanntmachungen als Open Data (data.gv.at), zusätzlich Plattformen wie auftrag.at, ANKÖ, vemap, ProVia.",
     "Frei nutzbar. TED-Inhalte stehen unter CC BY 4.0 (kommerzielle Weiterverwendung mit Quellenangabe erlaubt), TED hat eine offene API. Das ist die rechtssicherste Datenbasis – deckt aber nur den öffentlich-rechtlichen Teil (z. B. DB, ÖBB, Verbund, Netzbetreiber, Stadtwerke) ab.",
     "TED Legal Notice (ted.europa.eu/en/legal-notice) – CC BY 4.0; Beschluss 2011/833/EU; GWB/SektVO; BVergG 2018"),
    ("2. Öffentlich sichtbare Ausschreibungslisten auf Firmenwebsites (ohne Login)", PART,
     "BGH I ZR 224/12 (30.04.2014, Ryanair): Screen Scraping ist nicht per se unlauter; unzulässig erst, wenn technische Schutzmaßnahmen umgangen werden. AGB-Verbote binden Nicht-Vertragspartner nur eingeschränkt. Grenzen: Datenbankschutz sui generis (§§ 87a, 87b UrhG – keine Entnahme wesentlicher Teile, keine systematische Entnahme unwesentlicher Teile); EuGH C-762/19 CV-Online: Verletzung nur, wenn die Investition des Datenbankherstellers beeinträchtigt wird. TDM-Schranke § 44b UrhG erlaubt Vervielfältigung zur Analyse (auch kommerziell), außer bei maschinenlesbarem Nutzungsvorbehalt.",
     "Datenbankschutz §§ 76c, 76d UrhG (OGH 4 Ob 252/01i; Firmenbuch-Entscheidungen 4 Ob 17/02g, 4 Ob 11/07g). TDM: § 42h Abs 6 UrhG mit Nutzungsvorbehalt (maschinenlesbar bei Online-Werken). Lauterkeit nach § 1 UWG. Keine spezifische OGH-Rechtsprechung zu Scraping gefunden → höhere Rechtsunsicherheit.",
     "Eingeschränkt zulässig: Titel, Frist, Auftraggeber + Link zur Originalquelle indexieren und Kunden benachrichtigen ist vertretbar. Nicht die komplette Datenbank spiegeln, keine Unterlagen kopieren, robots.txt / TDM-Vorbehalt / AGB respektieren, schonende Abrufrate. Empfehlung: Betreiber vorab informieren und schriftliches OK einholen.",
     "BGH I ZR 224/12; EuGH C-202/12 Innoweb; EuGH C-762/19 CV-Online; § 44b, §§ 87a ff. UrhG (DE); §§ 42h, 76c ff. UrhG (AT)"),
    ("3. Login-geschützte Portale mit EIGENEM AlpX-Account", NO,
     "Mit der Registrierung werden die Portal-Nutzungsbedingungen Vertragsbestandteil. Verbote automatisierter Zugriffe und der Weitergabe an Dritte sind dann vertraglich bindend (EuGH C-30/14 Ryanair/PR Aviation: vertragliche Beschränkungen sind zulässig, gerade wenn kein gesetzlicher Datenbankschutz besteht). Registrierung als 'Lieferant' ohne Lieferabsicht = Täuschung über den Zweck → Sperre, ggf. Schadenersatz.",
     "Gleiches Ergebnis über das Vertragsrecht (ABGB). Zusätzlich § 864a ABGB (ungewöhnliche Klauseln) – ändert aber nichts am Grundsatz.",
     "Nicht zulässig ohne ausdrückliche Zustimmung des Portalbetreibers bzw. Auftraggebers. AlpX sollte sich nicht als Schein-Lieferant registrieren.",
     "EuGH C-30/14; AGB der jeweiligen Portale (Blatt 'Matrix', Spalte Nutzungsbedingungen)"),
    ("4. Login mit Zugangsdaten eines Kunden (Lieferant gibt AlpX sein Passwort)", NO,
     "§ 202a StGB (Ausspähen von Daten): strafbar ist der unbefugte Zugang zu besonders gesicherten Daten, die nicht für den Täter bestimmt sind; maßgeblich ist der Wille dessen, der über die Daten verfügt (Portalbetreiber/Auftraggeber), nicht nur des Account-Inhabers. Die Nutzung fremder Zugangsdaten gilt als Überwindung der Zugangssicherung. Zumindest Vertragsverstoß des Kunden, wenn die AGB persönliche Zugangsdaten vorschreiben.",
     "§ 118a StGB (seit 1.9.2023 bis zu 2 Jahre): verlangt Überwindung einer spezifischen Sicherheitsvorkehrung + Ausspähungs-/Schädigungsabsicht; Ermächtigungsdelikt. Mit Einwilligung des Account-Inhabers ist eine Strafbarkeit eher fernliegend, der AGB-Verstoß bleibt.",
     "Kein Passwort-Sharing / kein Scraping im Kundenaccount. Zulässig ist: Der Kunde legt – wo die Plattform das erlaubt – einen eigenen Benutzer für AlpX als Dienstleister/Agent an (z. B. sehen die SAP-Business-Network-Bedingungen ausdrücklich Nutzer vor, die als 'consultant or agent of a third party' handeln), oder er leitet die E-Mail-Einladungen an AlpX weiter.",
     "§ 202a StGB; § 118a StGB (BGBl. I 99/2023); SAP Business Network Terms of Use"),
    ("5. Vertraulichkeit der Anfrageunterlagen (RFQ, Leistungsverzeichnis, Pläne)", PART,
     "Anfrageunterlagen privater Auftraggeber sind regelmäßig vertraulich (Einkaufs-AGB, NDA, Portal-AGB); Schutz zusätzlich nach GeschGehG, wenn angemessene Geheimhaltungsmaßnahmen bestehen. Weitergabe an Dienstleister meist nur zulässig, wenn die Klausel Berater/Erfüllungsgehilfen mit gleicher Geheimhaltungspflicht erlaubt.",
     "Geschäftsgeheimnisschutz §§ 26a ff. UWG + vertragliche NDAs; gleiche Logik.",
     "Mit Kunden Mandatsvertrag inkl. 'back-to-back'-Geheimhaltung schließen; Unterlagen nur für genau diesen Kunden verarbeiten, nicht für das Matching anderer Kunden verwenden, nach Ende löschen.",
     "GeschGehG (DE); §§ 26a–26j UWG (AT)"),
    ("6. Weiterverteilung privater Ausschreibungen an andere Unternehmen (Matching)", NO,
     "Ohne Zustimmung des Auftraggebers liegt i. d. R. ein Verstoß gegen Vertraulichkeit/AGB vor, ggf. auch gegen den Datenbankschutz.",
     "Gleiches Ergebnis.",
     "Matching privater Anfragen an Dritte nur mit Opt-in des Auftraggebers (Buyer-Kooperation: der Konzern nutzt AlpX aktiv als zusätzlichen Kanal zur Lieferantensuche). Das ist zugleich das stärkste Geschäftsmodell.",
     "Vertragsrecht; GeschGehG; §§ 87b UrhG / 76d UrhG"),
    ("7. Kooperation / Datenlizenz mit dem Auftraggeber oder der Plattform", OK,
     "Vertraglich frei gestaltbar (Datenfeed, Schnittstelle, Weiterleitung von Anfragen, Lieferanten-Scouting-Auftrag).",
     "Gleiches Ergebnis.",
     "Rechtssicherster Weg zu privaten Daten. Ansatzpunkte: Einkauf/Supplier Management, Lieferantentage, Partnerprogramme der Plattformen (SAP, Coupa, SupplyOn …), Lizenz bei Aggregatoren (z. B. DTAD, ibau).",
     "—"),
    ("8. Lieferanten-Mandat (AlpX arbeitet im Auftrag eines registrierten Lieferanten)", PART,
     "Zulässig, wenn der Lieferant selbst registriert ist und AlpX nur die ihm zugegangenen Anfragen in seinem Auftrag auswertet (Dienstleister/Auftragsverarbeiter, NDA). Portal-AGB prüfen (Zusatznutzer, Weitergabe an Berater).",
     "Gleiches Ergebnis.",
     "Skalierbar über die eigenen Kunden: 'Bring your own portal access'. Technisch: E-Mail-Weiterleitung der Benachrichtigungen oder eigener Benutzer im Kunden-Account (nur wo erlaubt) – kein Scraping.",
     "Portal-AGB; DSGVO Art. 28 (Auftragsverarbeitung)"),
    ("9. Datenschutz (Ansprechpartner in Ausschreibungen)", PART,
     "Namen/E-Mails von Einkäufern sind personenbezogene Daten. Verarbeitung auf berechtigtes Interesse stützbar (Art. 6 Abs. 1 lit. f DSGVO), Informationspflicht Art. 14 DSGVO beachten, Datenminimierung.",
     "DSGVO + DSG; gleiche Logik.",
     "Personendaten minimieren, für Kontakte nur funktionale Adressen (einkauf@…) speichern.",
     "DSGVO Art. 6, 14"),
    ("10. Erstkontakt per E-Mail an Einkaufsabteilungen", PART,
     "§ 7 Abs. 2 UWG: Werbe-E-Mails brauchen grundsätzlich eine Einwilligung; im B2B-Bereich nach der Rechtsprechung strenger Maßstab. Ein individuelles, sachliches Kooperationsanschreiben an eine veröffentlichte Einkaufsadresse ist risikoärmer als Werbung, aber nicht risikofrei.",
     "§ 174 TKG 2021: E-Mail-Direktwerbung ohne vorherige Einwilligung ist grundsätzlich unzulässig – auch gegenüber Unternehmen.",
     "Erstkontakt bevorzugt über Kontakt-/Lieferantenformulare der Unternehmen, Lieferantentage/Messen, persönliche Netzwerke (Warm Intro) oder LinkedIn; E-Mails nur einzeln, individuell und sachlich (Kooperationsanfrage, kein Massenversand). Vorlage siehe Blatt 'Zugangswege & Vorlagen'.",
     "§ 7 UWG (DE); § 174 TKG 2021 (AT) – nicht mehr per Websuche verifiziert (Suchlimit), vor Kampagnen anwaltlich bestätigen lassen"),
]
lr = 5
for row in legal:
    for j, v in enumerate(row, start=1):
        cell = wl.cell(row=lr, column=j, value=v)
        cell.font, cell.alignment, cell.border = f_base, wrap_top, border
    wl.cell(row=lr, column=1).font = f_bold
    wl.cell(row=lr, column=2).alignment = center
    wl.cell(row=lr, column=2).font = f_sym
    wl.row_dimensions[lr].height = 175
    lr += 1
add_symbol_cf(wl, f"B5:B{lr-1}")
wl.freeze_panes = "B5"

# ================================================================ ZUGANGSWEGE & VORLAGEN
wz = wb.create_sheet("Zugangswege & Vorlagen")
wz["A1"] = "Zugangswege für AlpX – priorisiert"
wz["A1"].font = f_title
zcols = [("#", 5), ("Zugangsweg", 34), ("Zulässig?", 9), ("Reichweite", 30), ("Aufwand", 18), ("So geht's", 70)]
header_row(wz, 3, [c[0] for c in zcols], [c[1] for c in zcols])
ways = [
    (1, "Öffentliche Vergabedaten per API (TED, oeffentlichevergabe.de, data.gv.at Kerndaten)", OK,
     "Alle öffentlichen + Sektorenauftraggeber (Bahn, Netze, Energie, Kommunen, Flughäfen …)", "niedrig – technisch",
     "TED-API v3 anbinden (CC BY 4.0, Quellenangabe), DE-Bekanntmachungsservice und AT-Kerndaten (Open Data) ergänzen; nach CPV/NUTS filtern und matchen."),
    (2, "Kooperation mit dem Auftraggeber (Buyer-Side)", OK,
     "Genau die Konzerne, die mitmachen – dafür auch private RFQs und Lieferantensuche", "hoch – Vertrieb",
     "Einkauf/Lieferantenmanagement ansprechen: AlpX als zusätzlicher Kanal, um neue Lieferanten zu finden (Lieferantenscouting, Matching). Ausschreibungen werden vom Auftraggeber freigegeben (Feed/Export/Weiterleitung) → voll legal, auch Weitergabe an Dritte."),
    (3, "Lieferanten-Mandat (Kunde ist registrierter Lieferant)", PART,
     "Alle Portale, bei denen AlpX-Kunden registriert sind", "mittel – Onboarding je Kunde",
     "Kunde registriert sich selbst (z. B. SupplyOn, SAP Business Network, VW Group Supply, Strabag SPS), leitet Einladungen/Benachrichtigungen an AlpX weiter oder legt – wo erlaubt – einen AlpX-Benutzer an. Mandatsvertrag + NDA. Kein Passwort-Sharing, kein Scraping."),
    (4, "Partnerprogramme der Plattformen (SAP, Coupa, SupplyOn, Jaggaer …)", PART,
     "Alle Kunden einer Plattform (sehr groß)", "hoch – Partnerschaft",
     "Als App/Integrationspartner listen lassen (z. B. SAP Store/Partner Edge, Coupa App Marketplace). Gibt Zugang zu APIs im Auftrag von Kunden – nicht zu fremden Ausschreibungen. Details siehe Blatt 'Plattformen'."),
    (5, "Datenlizenz bei Aggregatoren (z. B. DTAD, ibau, Vergabe24, auftrag.at)", PART,
     "Öffentliche + teils private Bau-/Industrieausschreibungen", "Kosten – Lizenz",
     "Lizenzvertrag/API für Redistribution verhandeln; Aggregatoren erfassen auch private Ausschreibungen redaktionell. Weiterverwendung nur im Rahmen der Lizenz."),
    (6, "Öffentlich sichtbare Ausschreibungslisten auf Firmenwebsites beobachten", PART,
     "Einzelne Firmen mit öffentlicher Liste (siehe Matrix Spalte J = ✓)", "niedrig",
     "Nur Metadaten + Link, schonend, robots.txt/AGB respektieren; idealerweise Betreiber informieren und OK einholen."),
    (7, "Scraping hinter Login / Schein-Registrierung / Passwort-Sharing", NO,
     "—", "—", "Nicht machen: AGB-Verstoß, Vertraulichkeit, Datenbankschutz, Strafrechtsrisiko (§ 202a StGB DE / § 118a StGB AT)."),
]
zr = 4
for row in ways:
    for j, v in enumerate(row, start=1):
        cell = wz.cell(row=zr, column=j, value=v)
        cell.font, cell.alignment, cell.border = f_base, wrap_top, border
    wz.cell(row=zr, column=2).font = f_bold
    wz.cell(row=zr, column=3).alignment = center
    wz.cell(row=zr, column=3).font = f_sym
    wz.row_dimensions[zr].height = 80
    zr += 1
add_symbol_cf(wz, f"C4:C{zr-1}")

zr += 1
wz.cell(row=zr, column=1, value="Vorlage A – Kooperationsanfrage an den Konzerneinkauf (individuell anpassen, einzeln versenden)").font = Font(name=FONT, size=12, bold=True, color="1F3864")
zr += 1
tmpl_a = (
    "Betreff: Kooperationsanfrage – zusätzliche Lieferanten für Ihre Ausschreibungen über AlpX\n\n"
    "Sehr geehrte Damen und Herren,\n\n"
    "wir sind AlpX, ein österreichisches Technologieunternehmen. Wir helfen Unternehmen, passende Ausschreibungen zu finden, "
    "und Einkaufsabteilungen, qualifizierte Lieferanten und Nachunternehmer schneller zu identifizieren (KI-gestütztes Matching).\n\n"
    "Wir sehen, dass [Unternehmen] Lieferantenanfragen über [Portal, z. B. SAP Business Network / SupplyOn / eigenes Lieferantenportal] abwickelt. "
    "Gerne würden wir mit Ihnen besprechen, ob AlpX als zusätzlicher Kanal für ausgewählte Anfragen sinnvoll ist, z. B.:\n"
    "  • Sie geben ausgewählte Anfragen (Titel, Kurzbeschreibung, Frist, Link zum Portal) für die Lieferantensuche frei,\n"
    "  • wir schlagen Ihnen passende, vorqualifizierte Unternehmen vor, die sich dann regulär in Ihrem Portal registrieren,\n"
    "  • Vertraulichkeit und Ihre Portal-Nutzungsbedingungen bleiben vollständig gewahrt – Unterlagen bleiben in Ihrem Portal.\n\n"
    "Hätten Sie in den nächsten Wochen 20 Minuten für ein kurzes Gespräch? Falls Sie nicht zuständig sind, freuen wir uns über einen Hinweis auf die richtige Ansprechperson.\n\n"
    "Mit freundlichen Grüßen\n[Name] · AlpX Technologies · [Telefon] · [Website]\n\n"
    "Hinweis: Sie erhalten diese einmalige Anfrage, weil Ihre Einkaufsadresse für Lieferantenanfragen veröffentlicht ist. Wenn Sie keine weitere Kontaktaufnahme wünschen, antworten Sie bitte kurz – wir respektieren das selbstverständlich."
)
wz.cell(row=zr, column=1, value=tmpl_a)
wz.merge_cells(start_row=zr, start_column=1, end_row=zr, end_column=6)
wz.cell(row=zr, column=1).alignment = wrap_top
wz.cell(row=zr, column=1).font = f_base
wz.row_dimensions[zr].height = 330
zr += 2
wz.cell(row=zr, column=1, value="Vorlage B – Anfrage an Portal-/Plattformbetreiber (API / Datenzugang / Partnerschaft)").font = Font(name=FONT, size=12, bold=True, color="1F3864")
zr += 1
tmpl_b = (
    "Betreff: Anfrage Datenzugang/Partnerschaft – Ausschreibungsdaten [Plattform]\n\n"
    "Sehr geehrte Damen und Herren,\n\n"
    "AlpX unterstützt Unternehmen in DACH dabei, passende Ausschreibungen zu finden. Viele unserer Kunden sind bzw. werden Lieferanten auf [Plattform]. "
    "Wir möchten Ausschreibungsdaten ausschließlich auf vertraglich sauberer Basis nutzen und fragen daher an:\n"
    "  1. Gibt es eine API oder einen Datenfeed für öffentlich ausgeschriebene Anfragen (z. B. Discovery-/Public-Postings)?\n"
    "  2. Gibt es ein Partner- oder Integrationsprogramm, über das ein Lieferant einen Dienstleister wie AlpX für die Auswertung seiner Einladungen berechtigen kann?\n"
    "  3. Welche Bedingungen (Nutzungsrechte, Kosten, technische Vorgaben) würden gelten?\n\n"
    "Über einen kurzen Austausch würden wir uns freuen.\n\nMit freundlichen Grüßen\n[Name] · AlpX Technologies"
)
wz.cell(row=zr, column=1, value=tmpl_b)
wz.merge_cells(start_row=zr, start_column=1, end_row=zr, end_column=6)
wz.cell(row=zr, column=1).alignment = wrap_top
wz.cell(row=zr, column=1).font = f_base
wz.row_dimensions[zr].height = 230
zr += 2
wz.cell(row=zr, column=1, value="Vorlage C – Mandatsklausel für AlpX-Kunden (Lieferanten) – Entwurf, anwaltlich prüfen lassen").font = Font(name=FONT, size=12, bold=True, color="1F3864")
zr += 1
tmpl_c = (
    "Der Kunde beauftragt AlpX, die ihm von Auftraggebern über deren Lieferanten-/Ausschreibungsportale zugehenden Anfragen in seinem Namen und Auftrag auszuwerten. "
    "Der Kunde stellt AlpX die Anfragen ausschließlich auf dem Weg zur Verfügung, den die Nutzungsbedingungen des jeweiligen Portals erlauben (z. B. Weiterleitung von Benachrichtigungen oder eigener Benutzerzugang für Dienstleister). "
    "Eine Weitergabe persönlicher Zugangsdaten erfolgt nicht. AlpX verpflichtet sich, sämtliche Anfrageunterlagen mindestens im Umfang der Geheimhaltungspflichten des Kunden gegenüber dem Auftraggeber vertraulich zu behandeln, "
    "sie ausschließlich für den Kunden zu verwenden, nicht mit Dritten zu teilen und nach Zweckerreichung zu löschen. Personenbezogene Daten verarbeitet AlpX als Auftragsverarbeiter gemäß Art. 28 DSGVO."
)
wz.cell(row=zr, column=1, value=tmpl_c)
wz.merge_cells(start_row=zr, start_column=1, end_row=zr, end_column=6)
wz.cell(row=zr, column=1).alignment = wrap_top
wz.cell(row=zr, column=1).font = f_base
wz.row_dimensions[zr].height = 120

# ================================================================ ÜBERSICHT (first sheet)
wo = wb.create_sheet("Übersicht", 0)
wo.column_dimensions["A"].width = 58
for col in "BCD":
    wo.column_dimensions[col].width = 14
wo["A1"] = "Lieferanten- & Ausschreibungsportale DE/AT – Übersicht für AlpX"
wo["A1"].font = f_title
wo["A2"] = f"Stand {STAND}. Alle Kennzahlen unten sind Formeln auf Blatt 'Matrix' und aktualisieren sich bei Änderungen."
wo["A2"].font = f_sub
M = "Matrix"
rng = lambda col: f"{M}!${col}${HR+1}:${col}${MATRIX_LAST}"
for j, h in enumerate(["Kennzahl", "Gesamt", "DE", "AT"], start=1):
    c = wo.cell(row=4, column=j, value=h)
    c.font, c.fill, c.border, c.alignment = f_head, fill_head, border, Alignment(horizontal="center", vertical="center")
metrics = [
    ("Unternehmen / Einheiten erfasst", None, None),
    (f"Ausschreibungen ohne Login sichtbar ({OK})", "J", OK),
    (f"Ausschreibungen teilweise sichtbar ({PART})", "J", PART),
    (f"Öffentliche API vorhanden ({OK})", "L", OK),
    (f"API nur für angebundene Lieferanten/EDI ({PART})", "L", PART),
    (f"Abruf durch AlpX ohne Vereinbarung zulässig ({OK})", "M", OK),
    (f"… nur öffentlicher Teil zulässig ({PART})", "M", PART),
    (f"… nicht zulässig, nur mit Zustimmung ({NO})", "M", NO),
    (f"Öffentl./Sektorenauftraggeber → TED-Daten nutzbar ({OK})", "N", OK),
    (f"Teilweise Sektorenauftraggeber ({PART})", "N", PART),
    (f"Lieferanten-Mandat möglich – Selbstregistrierung offen ({OK})", "O", OK),
    ("Priorität A – öffentliche Daten sofort nutzbar", "R", "A*"),
    ("Priorität B – teilweise öffentlich + Kooperation", "R", "B*"),
    ("Priorität C – über Lieferanten-Mandat / Kooperation", "R", "C*"),
    ("Priorität D – nur über Kooperation", "R", "D*"),
    ("Nicht per Websuche verifiziert (Spalte AD = 'nein')", "AD", "nein*"),
]
orow = 5
for label, col, crit in metrics:
    wo.cell(row=orow, column=1, value=label)
    if col is None:
        wo.cell(row=orow, column=2, value=f"=COUNTA({rng('D')})")
        wo.cell(row=orow, column=3, value=f'=COUNTIF({rng("B")},"DE")')
        wo.cell(row=orow, column=4, value=f'=COUNTIF({rng("B")},"AT")')
    else:
        wo.cell(row=orow, column=2, value=f'=COUNTIF({rng(col)},"{crit}")')
        wo.cell(row=orow, column=3, value=f'=COUNTIFS({rng(col)},"{crit}",{rng("B")},"DE")')
        wo.cell(row=orow, column=4, value=f'=COUNTIFS({rng(col)},"{crit}",{rng("B")},"AT")')
    for j in range(1, 5):
        c = wo.cell(row=orow, column=j)
        c.font, c.border = f_base, border
        if j > 1:
            c.alignment = Alignment(horizontal="center")
            c.number_format = "0"
    orow += 1

orow += 1
wo.cell(row=orow, column=1, value="Kernaussagen").font = Font(name=FONT, size=12, bold=True, color="1F3864")
orow += 1
KEY_START = orow
wb._key_rows = (KEY_START,)  # placeholder for later fill
key_points = [
    "1. Praktisch kein privates Konzernportal (SAP Ariba, SupplyOn, Coupa, Eigenbau) bietet eine öffentliche API für Ausschreibungen. APIs/EDI gibt es nur für bereits angebundene Lieferanten bzw. für die Konzerne selbst.",
    "2. Die Inhalte privater Portale (RFQs, Unterlagen) liegen hinter Login/Einladung und sind per Nutzungsbedingungen + NDA vertraulich. Selbst abrufen (Scraping, Schein-Registrierung, Passwort-Sharing) ist für AlpX NICHT zulässig.",
    "3. Rechtssicher und sofort nutzbar: alle öffentlichen und Sektorenauftraggeber (Bahn, Netzbetreiber, Energie, Stadtwerke, Flughäfen, ÖBB, ASFINAG …) müssen oberschwellige Vergaben auf TED veröffentlichen (CC BY 4.0, offene API).",
    "4. Für private Konzernanfragen gibt es zwei legale Hebel: (a) Kooperation mit dem Einkauf (AlpX als Lieferanten-Scouting-Kanal) und (b) Mandat eigener Kunden, die dort registrierte Lieferanten sind (Einladungen weiterleiten, NDA).",
    "5. Viele Portale erlauben Selbstregistrierung (Spalte O = ✓) – AlpX kann Kunden aktiv beim Onboarding in diese Portale helfen; das ist ein eigenes Produkt-Feature (‚Portal-Onboarding-Service‘).",
    "6. Erstkontakt zum Einkauf: individuell, sachlich, bevorzugt über Lieferanten-/Kontaktformulare oder Netzwerk; in AT verlangt § 174 TKG 2021 für Werbe-E-Mails grundsätzlich eine Einwilligung – keine Massenmails.",
]
for kp in key_points:
    c = wo.cell(row=orow, column=1, value=kp)
    wo.merge_cells(start_row=orow, start_column=1, end_row=orow, end_column=4)
    c.font, c.alignment = f_base, wrap_top
    wo.row_dimensions[orow].height = 44
    orow += 1

orow += 1
wo.cell(row=orow, column=1, value="Blätter").font = Font(name=FONT, size=12, bold=True, color="1F3864")
orow += 1
for name, desc in [("Matrix", "Ein Unternehmen/Portal pro Zeile, Raster mit Hackerl/Kreuz (Spalten J–R), Details, Quellen. Filter in Kopfzeile."),
                   ("Plattformen", "Technik hinter den Portalen (SAP Ariba, SupplyOn, Coupa …), öffentliche Datenquellen mit API, Aggregatoren."),
                   ("Rechtslage DE-AT", "Was ist erlaubt? Szenario für Szenario mit Normen und Urteilen (DE + AT)."),
                   ("Zugangswege & Vorlagen", "Priorisierte Zugangswege + E-Mail-Vorlagen (Einkauf, Plattform) + Mandatsklausel.")]:
    wo.cell(row=orow, column=1, value=f"{name}: {desc}").font = f_base
    wo.merge_cells(start_row=orow, start_column=1, end_row=orow, end_column=4)
    wo.cell(row=orow, column=1).alignment = wrap_top
    wo.row_dimensions[orow].height = 28
    orow += 1
orow += 1
wo.cell(row=orow, column=1, value=("Methodik: Recherche ausschließlich über öffentliche Websuche (Unternehmens-, Portal- und Rechtsquellen), "
                                    "keine Registrierung/Logins. Direkte Seitenabrufe waren in der Recherche-Umgebung gesperrt; Fakten stützen sich auf Suchergebnisse. "
                                    "Zeilen mit Verifiziert = 'nein' sind aus Allgemeinwissen befüllt und müssen noch geprüft werden. "
                                    "Rechtliche Einordnung = Ersteinschätzung, keine Rechtsberatung.")).font = f_sub
wo.merge_cells(start_row=orow, start_column=1, end_row=orow, end_column=4)
wo.cell(row=orow, column=1).alignment = wrap_top
wo.row_dimensions[orow].height = 60

for sh in wb.worksheets:
    sh.page_setup.orientation = "landscape"
    sh.page_setup.paperSize = sh.PAPERSIZE_A4
    sh.sheet_properties.pageSetUpPr.fitToPage = True
    sh.page_setup.fitToWidth = 1
    sh.page_setup.fitToHeight = 0
    sh.sheet_view.zoomScale = 90
wb.active = 0
os.makedirs(os.path.dirname(OUT), exist_ok=True)
wb.save(OUT)
print("saved", OUT, "companies", len(companies), "platforms", len(platforms), file=sys.stderr)
