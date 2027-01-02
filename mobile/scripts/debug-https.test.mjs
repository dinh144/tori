import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, rm, stat, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { request } from 'node:https';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

test('the local certificate serves HTTPS and the proxy preserves secure cookies', { timeout: 10000 }, async (t) => {
  const directory = await mkdtemp(join(tmpdir(), 'tori-debug-https-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const scripts = join(directory, 'scripts');
  await mkdir(scripts);
  const script = join(scripts, 'debug-https.mjs');
  await writeFile(script, await readFile(new URL('debug-https.mjs', import.meta.url)));

  const cookie = '__Host-tori-guest=test; Path=/; Secure; HttpOnly';
  const upstream = createServer(async (incoming, outgoing) => {
    const body = await Array.fromAsync(incoming);
    outgoing.writeHead(201, { 'Set-Cookie': [cookie] });
    outgoing.end(JSON.stringify({
      method: incoming.method, path: incoming.url, origin: incoming.headers.origin,
      forwardedProto: incoming.headers['x-forwarded-proto'], body: Buffer.concat(body).toString(),
    }));
  });
  upstream.listen(0, '127.0.0.1');
  t.after(() => upstream.close());
  await once(upstream, 'listening');
  const proxy = spawn(process.execPath, [script, String(upstream.address().port)], { stdio: ['ignore', 'pipe', 'inherit'] });
  const exited = once(proxy, 'exit');
  t.after(async () => { proxy.kill(); await exited; });
  await Promise.race([
    once(proxy.stdout, 'data'),
    exited.then(([code]) => { throw new Error(`Proxy exited with status ${code}`); }),
  ]);

  const certificate = await readFile(join(directory, '.debug-https/res/raw/debug_localhost.pem'));
  const keyMode = (await stat(join(directory, '.debug-https/localhost-key.pem'))).mode;
  assert.equal(keyMode & 0o077, 0);

  const origin = 'https://localhost:5173';
  const send = (ca) => new Promise((resolve, reject) => {
    const call = request(`${origin}/api/cart?test=1`, {
      family: 4, ca, method: 'POST', headers: { Origin: origin },
    }, resolve);
    call.on('error', reject);
    call.end('test payload');
  });
  await assert.rejects(send(undefined), { code: 'DEPTH_ZERO_SELF_SIGNED_CERT' });
  const reply = await send(certificate);
  assert.equal(reply.statusCode, 201);
  assert.deepEqual(reply.headers['set-cookie'], [cookie]);
  assert.deepEqual(JSON.parse(Buffer.concat(await Array.fromAsync(reply)).toString()), {
    method: 'POST', path: '/api/cart?test=1', origin, forwardedProto: 'https', body: 'test payload',
  });
});
