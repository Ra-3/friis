import { describe, expect, it } from "vitest";

import { eventStream } from "../test/contract";
import { readEvents } from "./sse";

async function collect(chunks: string[]): Promise<unknown[]> {
  const events: unknown[] = [];
  for await (const event of readEvents(eventStream(chunks).body!)) events.push(event);
  return events;
}

describe("readEvents", () => {
  it("reads one JSON object per data line", async () => {
    const stream = 'data: {"seq":1,"type":"received"}\n\ndata: {"seq":2,"type":"drafted"}\n\n';
    expect(await collect([stream])).toEqual([
      { seq: 1, type: "received" },
      { seq: 2, type: "drafted" },
    ]);
  });

  it("waits for the rest of an event that arrives in pieces", async () => {
    const pieces = ['data: {"seq":1,"ty', 'pe":"received"}\n', '\ndata: {"seq":2,"type":"drafted"}\n\n'];
    expect(await collect(pieces)).toEqual([
      { seq: 1, type: "received" },
      { seq: 2, type: "drafted" },
    ]);
  });

  it("skips keep-alive comments and accepts CRLF line endings", async () => {
    const stream = ': ping\r\n\r\ndata: {"seq":1,"type":"received"}\r\n\r\n';
    expect(await collect([stream])).toEqual([{ seq: 1, type: "received" }]);
  });
});
