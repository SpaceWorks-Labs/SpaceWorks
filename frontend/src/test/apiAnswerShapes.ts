import type { ApiCall, Kind } from "./apiCallShapes";

/** What the API description (`openapi-schema.json`) says each operation answers, and how a client call compares. */
type Schema = { $ref?: string; type?: string; properties?: Record<string, Schema>; oneOf?: Schema[]; anyOf?: Schema[]; allOf?: Schema[] };
type Operation = { responses?: Record<string, { description?: string; content?: Record<string, { schema?: Schema }> }> };
export type ApiDescription = { paths: Record<string, Record<string, Operation>>; components: { schemas: Record<string, Schema> } };

function kindsOf(schema: Schema | undefined, api: ApiDescription, depth = 0): Kind[] {
  if (!schema || depth > 8) return ["any"];
  if (schema.$ref) return kindsOf(api.components.schemas[schema.$ref.split("/").pop()!], api, depth + 1);
  const parts = schema.oneOf ?? schema.anyOf ?? schema.allOf;
  if (parts) return [...new Set(parts.flatMap(part => kindsOf(part, api, depth + 1)))];
  if (schema.type === "array") return ["array"];
  if (schema.properties?.results?.type === "array") return [schema.properties.count ? "page" : "results"];
  return [!schema.type && !schema.properties ? "any" : !schema.type || schema.type === "object" ? "object" : "scalar"];
}

function answers(operation: Operation, api: ApiDescription): Kind[] {
  const kinds = new Set<Kind>();
  for (const [status, response] of Object.entries(operation.responses ?? {})) {
    if (!status.startsWith("2")) continue;
    if (!response.content || !Object.keys(response.content).length) kinds.add("empty");
    else for (const kind of kindsOf(response.content["application/json"]?.schema, api)) kinds.add(kind);
    // "The warranty, or an empty body when none is recorded." (DRF renders `Response(None)` as no body at all.)
    if (response.description?.includes("empty body")) kinds.add("empty");
  }
  return [...kinds];
}

const segments = (path: string) => path.split("/").filter(Boolean);
/** `{id}`, `{pk}` and `{event_id}` are numbers or keys; a word written there is a typing error. `{slug}` or `{kind}` takes a word. */
const isId = (parameter: string) => /^\{(.+_)?(id|pk)\}$/.test(parameter);
/** `*` in a client path is a value the source does not spell out. */
function score(client: string[], server: string[]): number {
  if (client.length !== server.length) return -1;
  let total = 0;
  for (const [index, part] of client.entries()) {
    const known = server[index];
    if (part.includes("**")) return -1;
    if (known === part) total += 3;
    // A value the source builds (`${id}`) means the parameter, not a literal route that happens to sit beside it.
    else if (known.startsWith("{")) {
      if (!part.includes("*") && isId(known) && !/^\d+$/.test(part)) return -1;
      total += part.includes("*") ? 2 : 0;
    }
    else if (part.includes("*") && new RegExp(`^${part.split("*").map(text => text.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join(".*")}$`).test(known)) total += 1;
    else return -1;
  }
  return total;
}

/** `guessed`: a value known only at run time stands where this route has a written word, so any such route would fit. */
type Answer = { path: string; kinds: Kind[]; guessed: boolean };

export function describeAnswers(api: ApiDescription) {
  const routes = Object.entries(api.paths).filter(([path]) => path.startsWith("/api/v1/"))
    .map(([path, item]) => ({ path, parts: segments(path.slice("/api/v1".length)), item }));
  const known = new Map<string, Answer[]>();
  /**
   * Every operation a call may reach, best match first; empty when the description has none. The slash at the end counts:
   * Django answers a POST without it with a redirect, which the browser follows as a GET, so the write is lost.
   */
  return (call: ApiCall): Answer[] => {
    const key = `${call.method} ${call.path}`;
    if (known.has(key)) return known.get(key)!;
    const wanted = segments(call.path), method = call.method.toLowerCase();
    const fitting = (sameEnd: boolean): Answer[] => {
      const ranked = routes.filter(route => route.item[method] && (route.path.endsWith("/") === call.path.endsWith("/")) === sameEnd)
        .map(route => ({ route, rank: score(wanted, route.parts) })).filter(row => row.rank >= 0);
      const best = Math.max(...ranked.map(row => row.rank));
      return ranked.filter(row => row.rank === best).map(({ route }) => ({ path: route.path, kinds: answers(route.item[method], api),
        guessed: wanted.some((part, index) => part.includes("*") && !route.parts[index].startsWith("{")) }));
    };
    let found = fitting(true);
    // `base + suffix`: the unknown end may bring its own slash. A number at the end (`/rooms/${id}`) cannot.
    if (!found.length && call.path.endsWith("/*")) found = fitting(false).filter(answer => answer.guessed);
    known.set(key, found);
    return found;
  };
}

/** Why the client's type cannot be right for this answer, or `null`. A client that ignores the body is fine. */
export function mismatch(call: ApiCall, server: Kind[]): string | null {
  if (call.kinds.includes("any") || server.includes("any") || call.kinds.every(kind => kind === "empty")) return null;
  const accepts = (kind: Kind) => call.kinds.includes(kind) || (kind === "page" && call.kinds.includes("results"))
    || (kind === "empty" && call.nullable);
  const missed = server.filter(kind => !accepts(kind));
  return missed.length ? `expects ${call.kinds.join("|")}, the server answers ${server.join("|")}` : null;
}

const at = (call: ApiCall) => `${call.file}:${call.line}`;
/** The reader could not tell which address or method this is, so nothing about the call is checked. */
export const unreadable = (call: ApiCall, answersFor: ReturnType<typeof describeAnswers>) => call.method === "*" || call.path.includes("**")
  || !segments(call.path).length || segments(call.path)[0].includes("*") || answersFor(call).some(answer => answer.guessed);

/**
 * Calls to an address or a method no route has. One place in the source can stand for several addresses and methods
 * (`archived ? "DELETE" : "POST"`); it is wrong when one of its addresses, or one of its methods, fits no route at all.
 */
export function withoutRoute(calls: ApiCall[], answersFor: ReturnType<typeof describeAnswers>): ApiCall[] {
  const sites = new Map<string, { call: ApiCall; found: boolean }[]>();
  for (const call of calls) if (!unreadable(call, answersFor)) sites.set(at(call), [...(sites.get(at(call)) ?? []), { call, found: answersFor(call).length > 0 }]);
  return [...sites.values()].flatMap(rows => rows.filter(({ call, found }) => !found
    && (!rows.some(row => row.found && row.call.path === call.path) || !rows.some(row => row.found && row.call.method === call.method))).map(({ call }) => call));
}
