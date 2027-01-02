import { guardNetwork, NetworkError } from "./errors";

/** The body of a SUCCESSFUL response. Every request function reads its answer here.
 *
 * "Done, nothing to add" is a success: 204 always, and 200/201/202 with an empty body (DRF renders
 * `Response(None)` and a bare `Response(status=202)` that way), but only when the answer is ours. Our server
 * puts `X-Request-ID` on every response; a proxy, a captive portal or a sign-in wall does not. An empty
 * answer without it, or one that is not JSON, says nothing about what the server did, so it is the "answer
 * was lost" error (`outcomeUnknown`) and never an empty list or a finished write.
 *
 * An empty read is `null`, because React Query refuses `undefined` as query data; an empty write is `undefined`.
 */
export async function readSuccessBody<T>(response: Response, method = "GET"): Promise<T> {
  const text = response.status === 204 ? "" : await guardNetwork(response.text());
  if (!text.trim()) {
    if (response.status !== 204 && !response.headers.get("X-Request-ID")) throw new NetworkError();
    return (method.toUpperCase() === "GET" ? null : undefined) as T;
  }
  try {
    return JSON.parse(text) as T;
  } catch (error) {
    throw new NetworkError(error);
  }
}
