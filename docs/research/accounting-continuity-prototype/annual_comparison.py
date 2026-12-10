"""Synthetic annual reported performance review; never infer organic growth."""
from accounting_continuity import review_pair, FIELDS
from share_basis import exact


def review_performance(old_revenue, new_revenue, old_profit, new_profit, coverage, cutoff):
    def result(reason, **extra):
        return dict(decision='synthetic_review_candidate' if reason == 'matched' else 'hold',
                    reason=reason, organicGrowth=None, productionAuthorized=False,
                    adjustmentAuthorized=False, valuationAuthorized=False, **extra)

    def rational(q):
        return {'numerator': str(q.numerator), 'denominator': str(q.denominator)}

    try:
        for old, new, concept in ((old_revenue, new_revenue, 'revenue'),
                                  (old_profit, new_profit, 'operating_profit')):
            check = review_pair(old, new, coverage, cutoff)
            if check['decision'] != 'synthetic_review_candidate':
                return result(check['reason'])
            if any(f['concept'] != concept for f in (old, new)):
                return result('wrong_concept')
        identity = tuple(k for k in FIELDS if k != 'concept') + ('start', 'end', 'filed', 'periodType', 'filing', 'scope')
        for revenue, profit in ((old_revenue, old_profit), (new_revenue, new_profit)):
            if any(not isinstance(revenue.get(k), str) or not revenue[k] or revenue[k] != profit.get(k) for k in identity):
                return result('cross_fact_identity_mismatch')
        facts = (old_revenue, new_revenue, old_profit, new_profit)
        if any(f.get('scope') != 'consolidated' or f.get('precision') != 'exact' or f.get('scale') != '1' for f in facts):
            return result('unsupported_scope_or_precision')
        if old_revenue['filing'] != new_revenue['filing'] or old_revenue['filed'] != new_revenue['filed']:
            return result('different_filing')
        a, b, c, d = (exact(f['value']) for f in facts)
        if a <= 0 or b <= 0:
            return result('nonpositive_revenue')
        return result('matched', basis='reported_comparison_synthetic_only',
                      reportedRevenueGrowthPercent=rational(100*(b-a)/a),
                      oldOperatingMarginPercent=rational(100*c/a),
                      newOperatingMarginPercent=rational(100*d/b),
                      operatingMarginChangeBasisPoints=rational(10000*(d/b-c/a)))
    except (KeyError, TypeError, ValueError, OverflowError):
        return result('malformed_input')
