/**
 * Read server-sent events from a fetch response body.
 *
 * The question stream is a POST, which the browser's EventSource cannot send, so the
 * body is read here: events are separated by a blank line, and each `data:` line
 * holds one JSON object. A chunk can end anywhere, so text is kept until its event
 * is complete.
 */
export async function* readEvents<T>(body: ReadableStream<Uint8Array>): AsyncGenerator<T> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  for (;;) {
    const { value, done } = await reader.read();
    pending += decoder.decode(value, { stream: !done }).replaceAll("\r\n", "\n");
    let end = pending.indexOf("\n\n");
    while (end >= 0) {
      const data = pending
        .slice(0, end)
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).trimStart())
        .join("\n");
      pending = pending.slice(end + 2);
      if (data) yield JSON.parse(data) as T;
      end = pending.indexOf("\n\n");
    }
    if (done) return;
  }
}
