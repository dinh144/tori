import { createServer } from "node:http";
import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";
import { HttpAgent } from "@ag-ui/client";

process.env.COPILOTKIT_TELEMETRY_DISABLED = "true";
process.env.DO_NOT_TRACK = "1";
const { AgentRunner, CopilotRuntime, createCopilotRuntimeHandler } = await import("@copilotkit/runtime/v2");
const basePath = "/api/copilotkit";
const runPath = `${basePath}/agent/default/run`;
const maxBody = 32 * 1024;
const api = new URL("/internal/chat/answer", process.env.TORI_API_ORIGIN ?? "http://api:8000");

class ShopRunner extends AgentRunner {
  run({ agent, input }) { return agent.run(input); }
  async isRunning() { return false; }
  async stop() { return false; }
}

async function serve(req, res) {
  if (req.method !== "POST" || req.url !== runPath) return res.writeHead(404).end();
  if (Number(req.headers["content-length"]) > maxBody) return res.writeHead(413, { Connection: "close" }).end();
  const left = new AbortController();
  res.once("close", () => left.abort());
  const signal = AbortSignal.any([left.signal, AbortSignal.timeout(27_000)]);
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > maxBody) {
      res.writeHead(413, { Connection: "close" }).end();
      return;
    }
    chunks.push(chunk);
  }
  const runtime = new CopilotRuntime({
    runner: new ShopRunner(),
    forwardHeaders: { allow: [] },
    exposeMemory: false,
    agents: {
      default: new HttpAgent({ url: api.href, fetch: async (_url, init) => {
        const { runId } = JSON.parse(init.body);
        if (!/^[0-9a-f]{32}$/.test(runId)) throw new Error("Invalid run");
        return fetch(new URL(`${api.pathname}/${runId}`, api), { redirect: "error", signal });
      } }),
    },
  });
  const handle = createCopilotRuntimeHandler({ runtime, basePath, activateChannels: false });
  const response = await handle(new Request(`http://runtime${runPath}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: Buffer.concat(chunks), signal,
  }));
  res.writeHead(response.status, { "Content-Type": response.headers.get("content-type") ?? "text/plain", "Cache-Control": "no-store" });
  if (response.body) await pipeline(Readable.fromWeb(response.body), res, { signal });
  else res.end();
}

const server = createServer({ requestTimeout: 5_000, headersTimeout: 5_000, connectionsCheckingInterval: 1_000 }, (req, res) => {
  serve(req, res).catch(() => {
    if (res.headersSent) res.destroy();
    else res.writeHead(502).end();
  });
});
server.listen(8787, process.env.HOST ?? "0.0.0.0");
