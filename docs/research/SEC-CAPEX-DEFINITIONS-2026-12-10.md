# SEC capital expenditure definitions — 2026-12-10

Source review for two data coverage gaps. These are ordinary corporate financial disclosures, not investigative findings. Values are separately reviewed report figures, not new accepted machine-readable archive observations.

## Amazon 2025
CIK 0001018724; accession 0001018724-26-000004; fiscal period 2025-01-01 through 2025-12-31.
https://www.sec.gov/Archives/edgar/data/1018724/000101872426000004/amzn-20251231.htm

Consolidated cash flow statement (USD millions): operating cash flow 139514; purchases of property and equipment (131819); proceeds from property and equipment sales and incentives 3499. Reported non-GAAP reconciliation: net purchases (128320), issuer-defined free cash flow 11194. Derived gross purchases basis: 139514 - 131819 = 7695. Both definitions must remain separate. Source display is negative for outflow; no raw XBRL sign, scale or exact concept verified. The report presents prior periods too, but this review accepts no automated mappings or historical backfill.

## NVIDIA fiscal 2026
CIK 0001045810; accession 0001045810-26-000021; fiscal period 2025-01-27 through 2026-01-25.
https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm
https://www.sec.gov/Archives/edgar/data/1045810/000104581026000019/q4fy26cfocommentary.htm

Cash flow statement reports USD 6042 million in purchases covering property, equipment AND intangible assets. Retained operating cash is USD 102718 million. Subtraction on that broader purchase basis gives USD 96676 million, not a PP&E-only free-cash-flow figure. Do not map the combined line to PaymentsToAcquirePropertyPlantAndEquipment. Further principal payment adjustments may be relevant to issuer-defined FCF; not validated here.

## Taxonomy and next steps
FASB's illustrative OCI taxonomy guide distinguishes ProfitLoss (includes noncontrolling interests) from NetIncomeLoss (attributable to parent):
https://xbrl.fasb.org/ix/?doc=..%2Fimpdocs%2FOCI_TIG%2Fothercompincome.htm
These are not blanket interchangeable income concepts. The two original annual reports were read as rendered HTML; original expanded QName, namespace version, contexts, units, sign, precision and exact tagged facts remain pending. Existing collector and normalizer are not changed; no live collection scheduled, no new archive observations or FCF coverage promoted. Previously measured strict coverage remains 38/56 latest FCF and 50/56 conversion.
