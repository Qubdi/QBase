"""Helper for the reseal tests (not a test module): the value formats of node-reference:server/src/introspect/crypto-box.ts, written and
read by a small Node script, because the Python test image has no AES-GCM library (the Python server will bring one,
and this file is then rewritten in Python). The script is the algorithm of crypto-box.ts alone, not the server's code:

  v1:iv:tag:data          scrypt(secret, "qubdidb-connection-box-v1[:purpose]", 32), AES-256-GCM
  v2/v3:salt:iv:tag:data  HKDF-SHA256(secret, salt, "qubdidb-box-v2:<purpose>", 32); v3 adds the AAD "<purpose>\\0<context>"
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess

SCRIPT = r"""
const c = require('crypto');
const ops = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const b64 = (b) => b.toString('base64');
const keyV2 = (secret, purpose, salt) =>
    Buffer.from(c.hkdfSync('sha256', secret, salt, `qubdidb-box-v2:${purpose ?? ''}`, 32));
const aad = (purpose, ctx) => Buffer.from(`${purpose ?? ''}\0${ctx}`, 'utf8');
const seal = (key, plain, extraAad) => {
    const iv = c.randomBytes(12);
    const cipher = c.createCipheriv('aes-256-gcm', key, iv, { authTagLength: 16 });
    if (extraAad) cipher.setAAD(extraAad);
    const data = Buffer.concat([cipher.update(plain, 'utf8'), cipher.final()]);
    return [iv, cipher.getAuthTag(), data];
};
const run = (o) => {
    if (o.op === 'legacy') {
        const base = 'qubdidb-connection-box-v1';
        const key = c.scryptSync(o.secret, o.purpose ? `${base}:${o.purpose}` : base, 32);
        const [iv, tag, data] = seal(key, o.plain);
        return ['v1', b64(iv), b64(tag), b64(data)].join(':');
    }
    if (o.op === 'encrypt') {
        const salt = c.randomBytes(16);
        const withCtx = o.context !== null && o.context !== undefined;
        const [iv, tag, data] = seal(keyV2(o.secret, o.purpose, salt), o.plain, withCtx ? aad(o.purpose, o.context) : null);
        return [withCtx ? 'v3' : 'v2', b64(salt), b64(iv), b64(tag), b64(data)].join(':');
    }
    if (o.op === 'decrypt') {
        try {
            const [v, s, i, t, d] = o.stored.split(':');
            if (v !== 'v2' && v !== 'v3') return { error: 'format' };
            const withCtx = v === 'v3';
            const dec = c.createDecipheriv('aes-256-gcm', keyV2(o.secret, o.purpose, Buffer.from(s, 'base64')), Buffer.from(i, 'base64'), { authTagLength: 16 });
            if (withCtx) dec.setAAD(aad(o.purpose, o.context));
            dec.setAuthTag(Buffer.from(t, 'base64'));
            return { plain: Buffer.concat([dec.update(Buffer.from(d, 'base64')), dec.final()]).toString('utf8') };
        } catch (e) { return { error: String(e.message) }; }
    }
};
process.stdout.write(JSON.stringify(ops.map(run)));
"""


def _node() -> str:
    found = os.environ.get("NODE") or shutil.which("node") or "/opt/node/bin/node"
    return found


def run(ops: list[dict]) -> list:
    out = subprocess.run([_node(), "-e", SCRIPT], input=json.dumps(ops), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def legacy(secret: str, purpose: str | None, plain: str) -> str:
    return run([{"op": "legacy", "secret": secret, "purpose": purpose, "plain": plain}])[0]


def encrypt(secret: str, purpose: str | None, plain: str, context: str | None = None) -> str:
    return run([{"op": "encrypt", "secret": secret, "purpose": purpose, "plain": plain, "context": context}])[0]


def decrypt(secret: str, purpose: str | None, stored: str, context: str | None = None) -> str | None:
    """The plain text of a v2/v3 value, or None when it does not open (wrong key, purpose or context)."""
    return run([{"op": "decrypt", "secret": secret, "purpose": purpose, "stored": stored, "context": context}])[0].get(
        "plain"
    )
