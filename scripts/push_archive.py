"""Idempotent authenticated metadata upload to the optional D1 Worker.

Normal mode uploads a rolling seven days. After provisioning a new database,
run python scripts/push_archive.py --backfill to upload all Git-backed months.
Never sends article bodies or prints an authentication token.
"""
from __future__ import annotations
import argparse
import json
import os
import re
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_PAYLOAD_BYTES = 440_000
MAX_ITEMS_PER_BATCH = 100
# Cloudflare workers.dev blocks default Python urllib User-Agent (Error 1010).
USER_AGENT = 'StockwatchResearch/1.0 (+https://stocks.nordl.dev)'

def _published(item):
    try:
        value = datetime.fromisoformat(str(item['published']).replace('Z', '+00:00'))
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None

def load_items(root=ROOT, *, backfill=False, now=None):
    now = now or datetime.now(timezone.utc)
    if backfill:
        paths = sorted((root / 'data' / 'news-store').glob('20??-??.json'))
        if not paths:
            raise FileNotFoundError('No monthly archive available for backfill')
    else:
        paths = [root / 'data' / 'news-archive.json']
    records = {}
    for path in paths:
        data = json.loads(path.read_text(encoding='utf8'))
        for item in data.get('items', []):
            when = _published(item)
            if not when or when > now + timedelta(days=1):
                continue
            if not backfill and when < now - timedelta(days=7):
                continue
            # The database needs a ticker; a story taken off its listing stays in the Git archive only.
            if not item.get('id') or item.get('ticker', '-') is None or not str(item.get('url', '')).startswith('https://'):
                continue
            item.pop('eventTypes', None)
            item.pop('eventTaxonomyVersion', None)
            records[item['id']] = item
    return sorted(records.values(), key=lambda x: (x['published'], x['id']))

def pack_batches(items, *, max_bytes=MAX_PAYLOAD_BYTES):
    batch = []
    for item in items:
        trial = batch + [item]
        serialized = json.dumps({'items': trial}, ensure_ascii=False, separators=(',', ':')).encode('utf8')
        if len(serialized) > max_bytes or len(trial) > MAX_ITEMS_PER_BATCH:
            if not batch:
                raise ValueError('One article exceeds the ingestion payload limit')
            yield batch
            batch = [item]
            check = json.dumps({'items': batch}, ensure_ascii=False, separators=(',', ':')).encode('utf8')
            if len(check) > max_bytes:
                raise ValueError('One article exceeds the ingestion payload limit')
        else:
            batch = trial
    if batch:
        yield batch

EVENT_TYPES = {
    'accelerated_bookbuild', 'major_holding_notification', 'major_holder_exit', 'block_sale', 'placement',
    'pdmr_trade', 'pdmr_associated_entity_trade', 'bond_at1', 'bond_t2',
    'disclosure_correction', 'analyst_rating_revision', 'analyst_target_revision',
}
MAX_EVENTS_PER_BATCH = 200


def _event_text(value, limit):
    """Match the Worker's UTF-16 length limits before sending a batch."""
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        return len(value.encode('utf-16-le')) <= 2 * limit
    except UnicodeEncodeError:
        return False


def build_event_rows(items, *, now=None):
    """Only private event processing derives candidates from news headlines."""
    from news_drivers import private_event_candidate
    items = (private_event_candidate(item) if isinstance(item, dict) and
             ('headline' in item or 'english' in item) else item for item in items)
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    classified_at = now.isoformat(timespec='seconds').replace('+00:00', 'Z')
    rows = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get('eventTypes'), list):
            continue
        if not _event_text(item.get('id'), 512) or not _event_text(item.get('ticker'), 40):
            continue
        version = item.get('eventTaxonomyVersion')
        if type(version) is not int or not 1 <= version <= 2**53 - 1:
            continue
        for event in item.get('eventTypes', []):
            if (not isinstance(event, dict) or not isinstance(event.get('type'), str)
                    or event['type'] not in EVENT_TYPES):
                continue
            basis = event.get('basis')
            if not _event_text(basis, 500):
                continue
            event_type = event['type']
            event_id = f"{item['id']}:{event_type}:v{version}"
            if not _event_text(event_id, 600):
                continue
            rows[event_id] = {
                'eventId': event_id, 'newsItemId': item['id'], 'ticker': item['ticker'],
                'eventType': event_type, 'classifierVersion': version,
                'evidenceBasis': basis, 'classifiedAt': classified_at,
            }
    return [rows[k] for k in sorted(rows)]


def pack_event_batches(events, *, max_bytes=MAX_PAYLOAD_BYTES):
    batch = []
    for event in events:
        trial = batch + [event]
        size = len(json.dumps({'events': trial}, ensure_ascii=False, separators=(',', ':')).encode('utf8'))
        if size > max_bytes or len(trial) > MAX_EVENTS_PER_BATCH:
            if not batch:
                raise ValueError('One event exceeds the ingestion payload limit')
            yield batch
            batch = [event]
            check = len(json.dumps({'events': batch}, ensure_ascii=False, separators=(',', ':')).encode('utf8'))
            if check > max_bytes:
                raise ValueError('One event exceeds the ingestion payload limit')
        else:
            batch = trial
    if batch:
        yield batch


def post_batches(url, token, batches, *, key):
    total = 0
    for batch in batches:
        payload = json.dumps({key: batch}, ensure_ascii=False, separators=(',', ':')).encode('utf8')
        request = urllib.request.Request(url, data=payload, headers={
            'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token,
            'User-Agent': USER_AGENT}, method='POST')
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                if response.status != 200:
                    raise RuntimeError(f'Database ingestion returned HTTP {response.status}')
                result = json.loads(response.read())
                if result.get('accepted') != len(batch):
                    raise RuntimeError(f'Database ingestion did not acknowledge the full {key} batch')
        except urllib.error.HTTPError as exc:
            error_code = 'unknown'
            try:
                body = exc.read(2048)
                if b'Error 1010' in body or b'error code: 1010' in body.lower():
                    error_code = 'cloudflare_browser_integrity_check'
                else:
                    error_code = json.loads(body).get('error', 'unknown')
            except (ValueError, TypeError):
                pass
            raise RuntimeError(f'D1 {key} ingestion rejected request: HTTP {exc.code} ({error_code})') from None
        total += len(batch)
    return total


def clean_token(value):
    """Trim Windows PowerShell BOM artifacts; never log or echo the secret."""
    token = (value or '').lstrip('\ufeff').strip()
    if token and not re.fullmatch(r'[0-9a-fA-F]{64}', token):
        raise ValueError('Invalid archive token encoding: rotate with deploy/repair-archive-secret.ps1')
    return token


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backfill', action='store_true')
    parser.add_argument('--include-events', action='store_true', help='Opt in to event upload only after migration and Worker acceptance')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--require-config', action='store_true', help='Fail if database ingestion is not configured')
    args = parser.parse_args(argv)
    dest = os.getenv('STOCKWATCH_ARCHIVE_URL', '').strip()
    token = clean_token(os.getenv('STOCKWATCH_ARCHIVE_TOKEN', ''))
    if not args.dry_run and (not dest or not token):
        if args.require_config:
            raise SystemExit('D1 archive recovery requires an endpoint and authentication; Git archive remains available')
        print('D1 archive push disabled: URL/token not configured; Git archive remains available')
        return 0
    if dest and (not dest.startswith('https://') or not dest.endswith('/api/news/ingest')):
        raise SystemExit('Archive endpoint must be an HTTPS /api/news/ingest URL')
    items = load_items(root, backfill=args.backfill)
    # A bad or future classifier record must not stop ordinary news uploads.
    event_rows = build_event_rows(items) if args.dry_run or args.include_events else []
    if args.dry_run:
        news_total = sum(len(batch) for batch in pack_batches(items))
        event_total = sum(len(batch) for batch in pack_event_batches(event_rows))
    else:
        # News rows must be acknowledged before event rows because the event
        # table has a foreign key to news_items.
        news_total = post_batches(dest, token, pack_batches(items), key='items')
        event_url = dest.removesuffix('/api/news/ingest') + '/api/events/ingest'
        event_total = post_batches(event_url, token, pack_event_batches(event_rows), key='events') if args.include_events else 0
    print(f'{"Validated" if args.dry_run else "Uploaded"} {news_total} unique news records and {event_total} structured events'
          + (' (full backfill)' if args.backfill else ' (rolling 7 days)'))
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
