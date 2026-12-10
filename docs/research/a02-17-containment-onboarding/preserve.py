"""Research-only patch generator; never edits a repository or runs a provider."""
import hashlib
BASE='0cae66220557b25dde3cd17a5a5d65efe19f7984'
RAW_SHA='466f881f5927300612cce17b6f9e4733e16f0967dca3c7831fb7a3e8cc2c6436'

def propose(raw):
    if hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=BASE:raise ValueError('publisher base mismatch')
    s=raw.decode();start='def main() -> None:\n';end='\n\nif __name__ == "__main__":'
    if s.count(start)!=1 or s.count(end)!=1:raise ValueError('ambiguous publisher boundary')
    a,b=s.split(start);_,tail=b.split(end)
    body='''def main() -> None:
    # Global hold: preserve the exact retained evidence, do not call providers.
    import hashlib
    retained = OUT.read_bytes()
    if hashlib.sha256(retained).hexdigest() != "'''+RAW_SHA+'''":
        raise ValueError("retained ESEF evidence changed; review required")
    print("ESEF_PUBLIC_HELD " + json.dumps({"changed": False, "publicationStatus": "held_pending_primary_verification"}), flush=True)
'''
    result=(a+body+end+tail).encode();compile(result,'publisher_candidate.py','exec');return result
