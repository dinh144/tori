import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, renameSync } from 'node:fs';
import { request } from 'node:http';
import { createServer } from 'node:https';
import { devNull } from 'node:os';
import { fileURLToPath } from 'node:url';

const upstream = Number(process.argv[2]);
if (!/^\d+$/.test(process.argv[2] ?? '') || upstream < 1 || upstream > 65535 || upstream === 5173) {
  console.error('Usage / Cách dùng: node scripts/debug-https.mjs <local HTTP port>');
  process.exit(2);
}

const directory = fileURLToPath(new URL('../.debug-https/', import.meta.url));
const key = `${directory}localhost-key.pem`;
const cert = `${directory}res/raw/debug_localhost.pem`;
if (!existsSync(key) || !existsSync(cert)) {
  process.umask(0o077);
  mkdirSync(`${directory}res/raw`, { recursive: true });
  execFileSync('openssl', [
    'req', '-config', devNull, '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '365',
    '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost',
    '-keyout', key, '-out', `${directory}localhost-cert.pem`,
  ], { stdio: ['ignore', 'ignore', 'pipe'] });
  renameSync(`${directory}localhost-cert.pem`, cert);
}

const server = createServer({ key: readFileSync(key), cert: readFileSync(cert) }, (incoming, outgoing) => {
  const proxy = request({
    hostname: '127.0.0.1', port: upstream, method: incoming.method, path: incoming.url,
    headers: { ...incoming.headers, 'x-forwarded-proto': 'https' },
  }, (reply) => {
    outgoing.writeHead(reply.statusCode, reply.headers);
    reply.pipe(outgoing);
  });
  proxy.on('error', () => {
    if (!outgoing.headersSent) outgoing.writeHead(502);
    outgoing.end();
  });
  outgoing.on('close', () => proxy.destroy());
  incoming.pipe(proxy);
});

server.listen(5173, '127.0.0.1', () => console.log('https://localhost:5173'));
