"""Completed ISO-week inventory review; never a financial-event or return series."""
from datetime import datetime, timedelta
from edition_manifest import day, load_pinned, compare_daily, METRICS


def completed_window(as_of):
    monday = day(as_of) - timedelta(days=day(as_of).weekday()+7)
    return [(monday+timedelta(days=i)).isoformat() for i in range(-1,7)]


def review_week(as_of, editions, trusted_pins):
    """Require prior Sunday plus seven daily editions; pins are external trust inputs."""
    out = dict(status='hold', reason='invalid_week_evidence', window=None,
               missingDates=[], weeklyInventoryDelta=None, financialEvents=None,
               weeklyReturns=None, productionAuthorized=False, publicationAuthorized=False)
    try:
        dates = completed_window(as_of)
        out['window'] = dict(baseline=dates[0], start=dates[1], end=dates[-1])
        if type(editions) is not dict or type(trusted_pins) is not dict or max(len(editions),len(trusted_pins)) > 64:
            return out
        missing = [d for d in dates if d not in editions or d not in trusted_pins]
        if missing:
            return out | dict(reason='incomplete_week', missingDates=missing)
        rows = []
        for d in dates:
            x = load_pinned(editions[d], trusted_pins[d])
            if x['reviewDate'] != d:
                return out | dict(reason='edition_date_mismatch')
            clock = x['sources']['SEC']['sourceClock']
            if datetime.strptime(clock, '%Y-%m-%dT%H:%M:%SZ').strftime('%Y-%m-%dT%H:%M:%SZ') != clock:
                return out | dict(reason='noncanonical_source_clock')
            rows.append(x)
        if len({x['kind'] for x in rows}) != 1:
            return out | dict(reason='mixed_edition_kinds')
        pairs = [compare_daily(editions[a], editions[b], trusted_pins[a], trusted_pins[b])
                 for a,b in zip(dates,dates[1:])]
        if any(p['status'] != 'review_only' for p in pairs):
            return out
        result = {}
        for name, metrics in METRICS.items():
            series = [x['sources'][name] for x in rows]
            issue = None
            seen = {}
            for x in series:
                prev = seen.setdefault(x['indexSha256'], x)
                if prev != x:
                    issue = 'inconsistent_index_identity'
                    break
            for i,pair in enumerate(pairs):
                if issue:
                    break
                p,q = series[i:i+2]
                change = pair['dailyInventoryDelta'][name]
                if change['status'] != 'net_inventory_delta':
                    issue = change['status']
                elif p['sourceClock'] == q['sourceClock'] and p != q:
                    issue = 'changed_snapshot_without_new_source_clock'
                elif any(p['counts'][k] != q['counts'][k] for k in ('issuers','listingReferences') if k in metrics):
                    issue = 'cohort_count_inconsistent'
            if issue:
                result[name] = dict(status='withheld', reason=issue)
                continue
            changes = [p['dailyInventoryDelta'][name]['counts'] for p in pairs]
            net = {k:sum(c[k] for c in changes) for k in metrics}
            if any(net[k] != series[-1]['counts'][k]-series[0]['counts'][k] for k in metrics):
                return out
            result[name] = dict(status='net_inventory_delta', counts=net,
                firstSourceClock=series[0]['sourceClock'], lastSourceClock=series[-1]['sourceClock'],
                snapshotUnchanged=all(x==series[0] for x in series))
        return out | dict(status='review_only', reason='inventory_not_financial_events',
                          editionKind=rows[0]['kind'], weeklyInventoryDelta=result)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return out
