// ajv against openapi.yaml, on requests AND responses.
//
// Responses too, because there is no TypeScript here: nothing else catches the day a controller
// starts returning a field the spec does not declare. A response that fails its own schema
// fails in CI, not in the browser (08-REPO-STRUCTURE, boundary 3).

export function validate(schemaName) {
  throw new Error('Not implemented');
}
