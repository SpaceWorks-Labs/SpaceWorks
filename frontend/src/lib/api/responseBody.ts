/** The body of a SUCCESSFUL response. Every request function reads its answer here.
 *
 * "Done, nothing to add" is a success: 204 always, and 200/201/202 with an empty body (DRF renders
 * `Response(None)` and a bare `Response(status=202)` that way). `response.json()` throws on those, which
 * showed the person a failure after the server had already done the work. A body that is not empty but does
 * not parse is still an error.
 *
 * An empty read is `null`, because React Query refuses `undefined` as query data; an empty write is `undefined`.
 */
export async function readSuccessBody<T>(response: Response, method = "GET"): Promise<T> {
  const text = response.status === 204 ? "" : await response.text();
  if (!text.trim()) return (method.toUpperCase() === "GET" ? null : undefined) as T;
  return JSON.parse(text) as T;
}
