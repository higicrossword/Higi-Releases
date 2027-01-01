"""Read-only QA proof; the permanent token never leaves the trusted client.
Requires cryptography. Signed GET proof is valid for 60 seconds, metadata only.
No inference, no POST, no redirects, no provider credentials at the client.
"""
import hashlib, time, re
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

PATHS = ('/transport/key','/ready','/models/openai','/models/anthropic','/models/gemini-3.8-flash','/models/gemini-3.5-flash-lite')

def key(token):
    if not re.fullmatch(rb'[A-Za-z0-9_-]{43}',token): raise ValueError('invalid credential')
    return Ed25519PrivateKey.from_private_bytes(hashlib.sha256(b'higi-qa-probe-key-v1\0'+token).digest())

def binding(token):
    return hashlib.sha256(token).hexdigest()+':'+key(token).public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()

def proof(token,path,origin,now=None):
    if path not in PATHS: raise ValueError('read-only allowlist')
    if not re.fullmatch(r'https://higi-server-qa\.[a-z0-9-]+\.workers\.dev',origin): raise ValueError('invalid QA origin')
    stamp=str(int(time.time() if now is None else now))
    message=f'higi-qa-probe-v1\nGET\n{origin}{path}\n{stamp}'.encode()
    return stamp+'.'+key(token).sign(message).hex()
