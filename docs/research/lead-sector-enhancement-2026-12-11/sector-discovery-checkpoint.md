# Lead sector discovery checkpoint — 2026-12-11

Research-only; no public release, production, collection, admission, schedule or spending authority. Continue existing A02-22 and A03-04 rather than competing implementation.

## Exact inputs

Approval commit `0063ce3691576aca6d0a473e10600c3810b989d0`, source commit `ba856f12a1c35c907078b3bb94b5ed05d0db6f3c`. PR #542 original head `da8b1a37db31b24b29b9cdf173ce0fc950eba12f`: eight returned workflow runs completed successfully, including visual audit 48707974115. This does not accept any new head or the 53-row integration. A02-22 branch head observed `175024a6c9616748f3ef91f46b530e2046c7929f`; signed admission log exists, not independently validated. Main observed `c30bd66dbf3e73e4e29747078733b17117ab6bde`.

## Independent direct connector/JS receipt

```json
{
  "checks": [
    {
      "name": "approval blob",
      "pass": true
    },
    {
      "name": "three pinned input blobs",
      "pass": true
    },
    {
      "name": "53 rows",
      "pass": true
    },
    {
      "name": "unique approved IDs",
      "pass": true
    },
    {
      "name": "exactly one match each",
      "pass": true
    },
    {
      "name": "41 observations",
      "pass": true
    },
    {
      "name": "12 projects",
      "pass": true
    },
    {
      "name": "source review IDs resolve",
      "pass": true
    },
    {
      "name": "all observations forbid comparison",
      "pass": true
    },
    {
      "name": "all projects coordinates unknown",
      "pass": true
    },
    {
      "name": "no execution authorization",
      "pass": true
    },
    {
      "name": "source records remain held",
      "pass": true
    },
    {
      "name": "missing fields confined to transport project optional fields",
      "pass": true
    },
    {
      "name": "SAF quantities and share valid",
      "pass": true
    },
    {
      "name": "known-share concentration bounds ordered",
      "pass": true
    },
    {
      "name": "boundary tests",
      "pass": true
    }
  ],
  "passed": 16,
  "total": 16,
  "absentOptionalFields": 49,
  "missing": [
    {
      "id": "project:GB:transpennine-upgrade",
      "field": "amountBasis"
    },
    {
      "id": "project:GB:transpennine-upgrade",
      "field": "estimateLow"
    },
    {
      "id": "project:GB:transpennine-upgrade",
      "field": "estimateHigh"
    },
    {
      "id": "project:GB:transpennine-upgrade",
      "field": "spentNominalAsOf20260331"
    },
    {
      "id": "project:GB:transpennine-upgrade",
      "field": "firstServiceTarget"
    },
    {
      "id": "project:GB:transpennine-upgrade",
      "field": "capacityBaseline"
    },
    {
      "id": "project:GB:transpennine-upgrade",
      "field": "capacityTarget"
    },
    {
      "id": "project:GB:transpennine-upgrade",
      "field": "capacityUnit"
    },
    {
      "id": "project:GB:east-west-rail",
      "field": "routeMiles"
    },
    {
      "id": "project:GB:east-west-rail",
      "field": "routeElectrifiedPct"
    },
    {
      "id": "project:GB:east-west-rail",
      "field": "estimateLow"
    },
    {
      "id": "project:GB:east-west-rail",
      "field": "estimateHigh"
    },
    {
      "id": "project:GB:east-west-rail",
      "field": "spentNominalAsOf20260331"
    },
    {
      "id": "project:GB:east-west-rail",
      "field": "firstServiceTarget"
    },
    {
      "id": "project:GB:east-west-rail",
      "field": "capacityBaseline"
    },
    {
      "id": "project:GB:east-west-rail",
      "field": "capacityTarget"
    },
    {
      "id": "project:GB:east-west-rail",
      "field": "capacityUnit"
    },
    {
      "id": "project:GB:hs2",
      "field": "routeMiles"
    },
    {
      "id": "project:GB:hs2",
      "field": "routeElectrifiedPct"
    },
    {
      "id": "project:GB:hs2",
      "field": "capacityBaseline"
    },
    {
      "id": "project:GB:hs2",
      "field": "capacityTarget"
    },
    {
      "id": "project:GB:hs2",
      "field": "capacityUnit"
    },
    {
      "id": "project:GB:lower-thames-crossing",
      "field": "amountBasis"
    },
    {
      "id": "project:GB:lower-thames-crossing",
      "field": "routeMiles"
    },
    {
      "id": "project:GB:lower-thames-crossing",
      "field": "routeElectrifiedPct"
    },
    {
      "id": "project:GB:lower-thames-crossing",
      "field": "estimateLow"
    },
    {
      "id": "project:GB:lower-thames-crossing",
      "field": "estimateHigh"
    },
    {
      "id": "project:GB:lower-thames-crossing",
      "field": "spentNominalAsOf20260331"
    },
    {
      "id": "project:GB:lower-thames-crossing",
      "field": "firstServiceTarget"
    },
    {
      "id": "project:GB:lower-thames-crossing",
      "field": "capacityBaseline"
    },
    {
      "id": "project:GB:lower-thames-crossing",
      "field": "capacityTarget"
    },
    {
      "id": "project:GB:lower-thames-crossing",
      "field": "capacityUnit"
    },
    {
      "id": "project:GB:luton-airport-expansion",
      "field": "amountBasis"
    },
    {
      "id": "project:GB:luton-airport-expansion",
      "field": "routeMiles"
    },
    {
      "id": "project:GB:luton-airport-expansion",
      "field": "routeElectrifiedPct"
    },
    {
      "id": "project:GB:luton-airport-expansion",
      "field": "estimateLow"
    },
    {
      "id": "project:GB:luton-airport-expansion",
      "field": "estimateHigh"
    },
    {
      "id": "project:GB:luton-airport-expansion",
      "field": "spentNominalAsOf20260331"
    },
    {
      "id": "project:GB:luton-airport-expansion",
      "field": "firstServiceTarget"
    },
    {
      "id": "project:GB:gatwick-northern-runway",
      "field": "amountBasis"
    },
    {
      "id": "project:GB:gatwick-northern-runway",
      "field": "routeMiles"
    },
    {
      "id": "project:GB:gatwick-northern-runway",
      "field": "routeElectrifiedPct"
    },
    {
      "id": "project:GB:gatwick-northern-runway",
      "field": "estimateLow"
    },
    {
      "id": "project:GB:gatwick-northern-runway",
      "field": "estimateHigh"
    },
    {
      "id": "project:GB:gatwick-northern-runway",
      "field": "spentNominalAsOf20260331"
    },
    {
      "id": "project:GB:gatwick-northern-runway",
      "field": "firstServiceTarget"
    },
    {
      "id": "project:GB:gatwick-northern-runway",
      "field": "capacityBaseline"
    },
    {
      "id": "project:GB:gatwick-northern-runway",
      "field": "capacityTarget"
    },
    {
      "id": "project:GB:gatwick-northern-runway",
      "field": "capacityUnit"
    }
  ],
  "derivedResearchOnly": {
    "reportedMinusCertifiedMillionLitres": 78,
    "certifiedToReportedRatio": 0.8040201005025126,
    "countryHHILowerBound": 0.4624000000000001,
    "countryHHIUpperBound": 0.5648000000000001,
    "assumptions": "Approximate reported share; mutually exclusive country shares with common denominator. Remaining shares unknown. Lower bound is an infimum; upper bound assumes all remaining share in one other origin. Not a measured HHI or a forecast. Reported-certified difference is not necessarily rejection."
  }
}
```

## Proposed shared Discovery Engine research capabilities (not production implementation)

- Partial-share supply concentration: only compute bounds on compatible denominator, period, geography and mutually exclusive categories. When full distribution is unavailable, never output an exact HHI. Keep origin separate from refinery or finished fuel imports. Treat rounded inputs as approximate; use source precision when available. For 68% one-origin share, nominal HHI bounds are 0.4624–0.5648. Do not cross-multiply country share with fuel litres unless mass/volume and denominator are established. The 78m litre reported-certified gap is descriptive, not a rejection rate.
- Infrastructure stage transition: maintain stable project IDs, evidence date, stage, amount basis and currency; distinguish planned, consented, funded, awarded, constructed, commissioned. No inferred contractors, sums across incompatible bases, assumed delivery or invented geography. Unknown optional project fields may be omitted or explicit null; never zero-filled. Do not rank cross-vintage observations flagged comparison-ineligible.
- Procurement watch: match evidence-backed buyer, supplier and project identities, separate award decision, signed contract, delivery and commissioning. Existing held awards are not public records. Research leads are not new authorization.

## Handoff

A03 integrate exactly approved 53 rows and preserve prior approved data, source metadata and null semantics. A02 reuse existing adapters and add evidence-gated capabilities only after contract review; no parallel backend. A01 future research priorities: full SAF country/feedstock distribution, producer and refinery capacities, policy mandate and offtake evidence; official historical transport/health datasets; procurement evidence. No automatic collection, new provider, company admission or publication approval granted here. Native tests not run by lead in this checkpoint; the above are direct checks only.
