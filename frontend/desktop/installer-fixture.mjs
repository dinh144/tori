import { execFileSync } from "node:child_process";
import { appendFileSync, copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createServer } from "node:https";
import { join } from "node:path";

const dir = join(process.env.RUNNER_TEMP, "counter-fixture");
const origin = "https://127.0.0.1:18912";

if (process.argv[2] === "prepare") {
  mkdirSync(dir);
  // Git for Windows ships OpenSSL. Other hosted runners supply it on PATH.
  const openssl = process.platform === "win32"
    ? join(process.env.ProgramFiles, "Git", "usr", "bin", "openssl.exe")
    : "openssl";
  const run = (...args) => execFileSync(openssl, args, { cwd: dir, stdio: "inherit" });
  writeFileSync(join(dir, "ca.cnf"), [
    "[req]", "distinguished_name=dn", "x509_extensions=ca", "[dn]", "[ca]",
    "basicConstraints=critical,CA:TRUE", "keyUsage=critical,keyCertSign", "",
  ].join("\n"));
  run("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-config", "ca.cnf",
    "-subj", "/CN=Counter smoke CA",
    "-keyout", "ca.key", "-out", "ca.pem");
  run("req", "-new", "-newkey", "rsa:2048", "-nodes", "-config", "ca.cnf", "-subj", "/CN=127.0.0.1",
    "-keyout", "server.key", "-out", "server.csr");
  writeFileSync(join(dir, "server.ext"), "subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth\n");
  run("x509", "-req", "-in", "server.csr", "-CA", "ca.pem", "-CAkey", "ca.key",
    "-CAcreateserial", "-days", "1", "-extfile", "server.ext", "-out", "server.pem");
  const html = "dist-counter/index.html";
  const page = readFileSync(html, "utf8");
  if (!page.includes("</body>")) throw new Error("Missing counter HTML body");
  copyFileSync("desktop/installer-page.mjs", "dist-counter/installer-page.js");
  writeFileSync(html, page.replace(
    "</body>", '<script type="module" src="./installer-page.js"></script></body>',
  ));
} else {
  let stage = 0;
  createServer({
    key: readFileSync(join(dir, "server.key")),
    cert: readFileSync(join(dir, "server.pem")),
  }, (request, response) => {
    request.resume();
    const route = `${request.method} ${request.url}`;
    console.log(route);
    if (request.headers.origin !== origin) {
      response.writeHead(403, { "Content-Type": "application/json" }).end("{}");
    } else if (route === "GET /api/me") {
      stage = 1;
      response.writeHead(401, { "Content-Type": "application/json" }).end("{}");
    } else if (route === "POST /api/auth/login" && stage === 1) {
      stage = 2;
      response.writeHead(401, { "Content-Type": "application/json" }).end("{}");
    } else if (route === "POST /api/logout" && stage === 2) {
      // The bundled page sends this marker only after observing the refusal.
      stage = 0;
      appendFileSync(join(dir, "rendered"), "sign-in and refusal\n");
      response.writeHead(204).end();
    } else {
      response.writeHead(500, { "Content-Type": "application/json" }).end("{}");
    }
  }).listen(18912, "127.0.0.1", () => writeFileSync(join(dir, "ready"), ""));
}
