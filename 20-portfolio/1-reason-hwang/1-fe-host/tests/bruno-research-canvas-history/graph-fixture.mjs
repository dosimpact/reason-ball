import { createServer } from "node:http";
import process from "node:process";

// One seeded thread is sufficient to test how the Host indexes Graph changes.
const threadId = "00000000-0000-4000-8000-000000000001";
const draft = {
  document: { id: "history-1", threadId, title: "History 1" },
  revision: 0,
};

createServer(async (request, response) => {
  const send = (status, body) => {
    response.writeHead(status, { "Content-Type": "application/json" });
    response.end(JSON.stringify(body));
  };
  if (request.url === `/research-canvas/drafts/${threadId}`) {
    if (request.method === "GET") return send(200, draft);
    if (request.method === "PATCH") {
      let text = "";
      for await (const chunk of request) text += chunk;
      const { expectedRevision, changes } = JSON.parse(text);
      if (expectedRevision !== draft.revision) return send(409, { message: "Revision mismatch" });
      draft.document.title = changes.title;
      draft.revision++;
      return send(200, draft);
    }
  }
  if (request.url === `/threads/${threadId}/runs/stream` && request.method === "POST") {
    draft.revision++;
    response.writeHead(200, { "Content-Type": "text/event-stream" });
    return response.end("event: end\ndata: {}\n\n");
  }
  return send(404, { message: "Fixture route missing" });
}).listen(Number(process.env.FIXTURE_PORT ?? 46293), "127.0.0.1");
