"""Versioned multi-label headline/form classification. No price or sentiment scoring."""
import re
VERSION=1
EVENT_TAXONOMY_VERSION=1

# Deterministic headline-only event taxonomy. These labels describe the reported
# event type, not its truth, legal status, market impact or causal significance.
EVENT_PATTERNS={
 "accelerated_bookbuild":r"\b(accelerated bookbuild(?:ing)?|accelerated placing|bookbuild(?:ing)?|akseler(?:t|te) bookbuild(?:ing)?|akseler(?:t|te) plassering|accelererad bookbuilding|accelererat bookbuilding|accelereret bookbuilding)\b",
 "major_holding_notification":r"\b(major (?:share)?holdings?|notification of major holdings?|major shareholder notification|flagging notification|flaggemelding|melding om flaggepliktig|flaggningsmeddelande|storaktion[aæ]rmeddelelse|liputusilmoitus|ilmoitus huomattavasta omistusosuudesta)\b",
 "major_holder_exit":r"\b(?:sells|sold|disposed of|exited)\s+(?:(?:its|their|his|her|the)\s+)?(?:entire|whole|full|all)\s+(?:\d+(?:[.,]\d+)?%\s+)?(?:stake|holding|shareholding|position|shares)\b|\b(?:selger|solgt) seg helt ut\b",
 "block_sale":r"\b(block sale|block trade|sale of existing shares|existing share sale|large shareholding sale|blokksalg|storpost|aksjepost til salgs|blockaffär|blockhandel|stor aktiepost till salu|storaktionær sælger|storaktionaer saelger)\b",
 "placement":r"\b(private placement|placement of shares|share placement|directed issue|rettet emisjon|rettet emission|riktad emission|suunnattu osakeanti|emisjon|plassering av aksjer)\b",
 "pdmr_associated_entity_trade":r"\b(closely associated (?:with|company|entity|undertaking)|associated (?:with|company|entity|undertaking)|n(?:ae|a)rst(?:ae|a)ende foretak|n(?:ae|a)rst(?:ae|a)ende selskap|närstående företag|närstående bolag|naerstaaende foretak|naertstaaende virksomhed|naertstaende virksomhed|lähipiiriin kuuluva yhteisö)\b",
 "pdmr_trade":r"\b(primary insider|pdmr|person discharging managerial responsibilities|prim(?:ae|a)rinnsider|primärinsider|primaerinsider|primær insider|primærinsider|meldepliktig innsidehandel|mandatory notification of trade by primary insider)\b",
 "bond_at1":r"\b(additional tier ?1|at1|tier ?1 capital)\b",
 "bond_t2":r"\b(tier ?2|t2 capital|subordinated tier ?2)\b",
 "disclosure_correction":r"\b(correction|corrected|corrects|amended announcement|rettelse|korrigering|korrigert|endringsmelding|rättelse|raettelse|berigtigelse|korjaus|berichtigung)\b",
 "analyst_rating_revision":r"\b(upgrad(?:e|es|ed|ing)|downgrad(?:e|es|ed|ing)|reiterat(?:e|es|ed)|oppgrader(?:er|te|ing)|nedgrader(?:er|te|ing)|hever anbefaling|senker anbefaling|höjer rekommendation|hojer rekommendation|sänker rekommendation|saenker rekommendation|opjusterer anbefaling|nedjusterer anbefaling|nostaa suositusta|laskee suositusta)\b",
 "analyst_target_revision":r"\b(price target|target price|kursm[aå]l|target raised|target cut|raises target|cuts target|hever kursm[aå]l|senker kursm[aå]l|riktkurs|höjer riktkurs|hojer riktkurs|sänker riktkurs|saenker riktkurs|kursmål|kursmaal|kursmålet|kursmaalet|kursmål hæves|kursmaal haeves)\b",
}

TOPICS={
 "numbers":r"\b(earnings|quarterly results|annual report|net profit|revenue|ebitda|ebit|gross margin|dividend|buyback|cash flow|resultat|omsetning|utbytte|vinst|omsattning|utdelning|quartalszahlen|gewinn|umsatz)\b",
 "prices":r"\b(alumini(?:um|m)|alumina|aluminiumpris(?:en|er)?|salmon prices?|laksepris(?:en|er)?|feed prices?|electricity prices?|power prices?|strompris(?:en|er)?|kraftpris(?:en|er)?|freight rates?|tanker rates?|charter rates?|oil prices?|oljepris(?:en|er)?|natural gas prices?|commodity prices?|interest rates?|rente(?:n|r)?|exchange rates?)\b",
 "operations":r"\b(production volumes?|production record|harvest volumes?|harvested|slaktevolum|produksjonsrekord|production outage|plant outage|capacity utilization|fleet deliveries|vessel deliveries|smelter shutdown|factory shutdown|manufacturing capacity|production ramp|operating update|trading update)\b",
 "potential":r"\b(new contracts?|contract award|contract awarded|signed (?:a |an )?(?:contract|agreement)|supply agreement|order backlog|new orders|new project|expansion plans?|investment plans?|product launch|guidance|outlook|profit warning|oppkjop|fusjon|kontrakt|avtale|prognos|resultatvarsel)\b",
 "risk":r"\b(export controls?|export restrictions?|sanctions?|lawsuit|regulatory investigation|antitrust|recall|cyberattack|bankruptcy|tax dispute|skattesak|sea lice|lakselus|mortality|supply disruption|debt covenant|profit warning|resultatvarsel|strike action|tariffs?|tollsatser)\b",
}
CATEGORY_MAP={"Earnings / results":"numbers","Dividends":"numbers","Capital & ownership":"numbers","M&A":"potential","Guidance":"potential","Contracts":"potential"}
def _supported_event(name, text):
    if name == "major_holder_exit":
        return not re.search(r"\b(?:may|might|could|would|if|plans?|considers?|potential|possible|proposed|intends?|expects?|rumou?rs?|denies|not|never|no|hasn't|option|seeks?|explores?)\b|\?", text, re.I)
    if name == "analyst_rating_revision":
        return re.search(r"\b(?:recommendation|anbefaling|rekommendation|suositusta|(?:to|til|from|as|at|its) (?:a )?(?:buy|sell|hold|neutral|underperform|outperform|overweight|underweight|kjøp|salg)|(?:buy|hold|sell) rating)\b", text, re.I)
    if name in ("pdmr_trade", "pdmr_associated_entity_trade"):
        if name == "pdmr_associated_entity_trade" and not re.search(
                r"\b(?:closely associated|pdmr|primary insider|nærstående|närstående|narstaende|naerstaaende|naertstaende|naertstaaende|lähipiiriin)\b", text, re.I):
            return False
        return re.search(r"\b(?:trades?|transactions?|purchases?|purchased|bought|buys|sells|sold|acquired|disposed|kjøper|kjøpt|selger|solgt|köper|sålt|säljer|handel|innsidehandel|transaksjoner|transaktioner)\b", text, re.I)
    return True


def private_event_candidate(item):
    """Classify a copy at the private archive boundary. Never trust saved tags."""
    headline = item.get("headline") or item.get("english")
    return dict(item, eventTaxonomyVersion=EVENT_TAXONOMY_VERSION,
                eventTypes=classify_events(item, headline if isinstance(headline, str) else ""))


def classify_events(item,text):
    """Return explicit event-type evidence from a relevant headline only.

    This is a deterministic candidate classifier. It does not verify the event,
    identify counterparties, infer beneficial ownership, or assess legality.
    """
    if item.get("relevance") not in ("strong","mentioned"):
        return []
    return [{"type":name,"basis":"headline phrase: "+match.group(0)}
            for name,expression in EVENT_PATTERNS.items()
            if (match:=re.search(expression,text,re.I)) and _supported_event(name, text)]

def classify(item,text):
    """Only classify relevant records. Attention is the complete relevant feed,
    deliberately not a topic or a hype/sentiment label."""
    if item.get("relevance") not in ("strong","mentioned"):
        return []
    reasons={}
    form=item.get("form")
    if item.get("sourceFeed")=="sec_edgar" and item.get("match")=="issuer_code":
        # 8-K and 6-K are heterogeneous; their generic titles give no topic.
        if isinstance(form,str) and form.removesuffix("/A") in ("10-K","10-Q","20-F","40-F"):
            reasons["numbers"]="periodic SEC report"
    # Existing topic classification is less specific than a filing form. Keep
    # its category provenance, never imply that a headline is a verified fact.
    category=item.get("category")
    if category in CATEGORY_MAP:
        reasons.setdefault(CATEGORY_MAP[category],"headline category: "+category)
    for name,expression in TOPICS.items():
        match=re.search(expression,text,re.I)
        if match:reasons.setdefault(name,"headline phrase: "+match.group(0))
    return [{"driver":name,"basis":basis} for name,basis in sorted(reasons.items())]
