"""Encrypted QA-only transport. The server public key must be independently pinned."""
import base64, hashlib, json, os, re, subprocess, time
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from qa_signed_probe import key, proof

def origin_ok(origin):
    if not re.fullmatch(r'https://higi-server-qa\.[a-z0-9-]+\.workers\.dev',origin):
        raise ValueError('invalid QA origin')

def envelope(origin, token, pinned, payload, mode='probe'):
    origin_ok(origin)
    if not re.fullmatch(r'04[a-f0-9]{128}',pinned) or mode not in ('probe','decode'):
        raise ValueError('invalid pin or mode')
    if len(payload)>19_000_000: raise ValueError('payload limit')
    server=ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(),bytes.fromhex(pinned))
    eph=ec.generate_private_key(ec.SECP256R1())
    pub=eph.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint).hex()
    ident=os.urandom(16).hex(); stamp=str(int(time.time())); iv=os.urandom(12)
    aad=f'higi-qa-transport-v1\n{origin}\n{ident}\n{stamp}\n{mode}\n{pub}'.encode()
    shared=eph.exchange(ec.ECDH(),server)
    keys=HKDF(algorithm=hashes.SHA256(),length=64,salt=bytes.fromhex(ident),info=b'higi-qa-transport-v1').derive(shared)
    cipher=AESGCM(keys[:32]).encrypt(iv,payload,aad)
    signature=key(token).sign(aad+b'\n'+iv.hex().encode()+b'\n'+hashlib.sha256(cipher).hexdigest().encode())
    data=dict(id=ident,stamp=stamp,mode=mode,ephemeral=pub,iv=iv.hex(),cipher=base64.b64encode(cipher).decode(),signature=signature.hex())
    def open_reply(reply):
        if set(reply)!={'id','iv','cipher'} or reply['id']!=ident: raise ValueError('unsealed reply')
        return json.loads(AESGCM(keys[32:]).decrypt(bytes.fromhex(reply['iv']),base64.b64decode(reply['cipher'],validate=True),aad+b'\nresponse'))
    return data,open_reply

def post(origin,data):
    origin_ok(origin)
    r=subprocess.run(['curl','--silent','--show-error','--max-time','155','--max-redirs','0','--proto','=https','--request','POST','--header','Content-Type: application/json','--data-binary','@-','--write-out','\n%{http_code}',origin+'/transport'],input=json.dumps(data,separators=(',',':')).encode(),capture_output=True,check=True)
    raw,status=r.stdout.rsplit(b'\n',1)
    if len(raw)>8_000_000: raise ValueError('response limit')
    return int(status),json.loads(raw)

def exchange(origin,token,pinned,payload,mode='probe',http=post):
    data,unseal=envelope(origin,token,pinned,payload,mode)
    status,reply=http(origin,data)
    if status!=200: raise ValueError(f'transport rejected: HTTP {status}')
    return unseal(reply)

def get_public_key(origin,token):
    origin_ok(origin)
    header='X-Higi-QA-Proof: '+proof(token,'/transport/key',origin)
    r=subprocess.run(['curl','--silent','--show-error','--max-time','30','--max-redirs','0','--proto','=https','--config','-','--write-out','\n%{http_code}',origin+'/transport/key'],input=('header = "'+header+'"\n').encode(),capture_output=True,check=True)
    b,st=r.stdout.rsplit(b'\n',1)
    if st!=b'200':raise ValueError('public key unavailable: HTTP '+st.decode())
    value=json.loads(b)['publicKey']
    if not re.fullmatch(r'04[a-f0-9]{128}',value):raise ValueError('bad public key')
    return value
