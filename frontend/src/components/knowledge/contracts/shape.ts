/** Tiny runtime shape guard used by the contract tests: a spec per key, problems returned as text. */
export type Spec = 'string' | 'number' | 'boolean' | 'any' | `${'string' | 'number' | 'boolean' | 'any'}?` | { [key: string]: Spec } | [Spec];

const isRec = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v);

/** Problems when `value` does not match `spec`; a trailing `?` allows null or missing. Extra keys are not problems. */
export function conforms(value: unknown, spec: Spec, path = '$'): string[] {
  if (typeof spec === 'string') {
    const optional = spec.endsWith('?');
    const type = optional ? spec.slice(0, -1) : spec;
    if (value == null) return optional ? [] : [`${path} is missing`];
    return type === 'any' || typeof value === type ? [] : [`${path} should be ${type}, got ${typeof value}`];
  }
  if (Array.isArray(spec)) {
    if (!Array.isArray(value)) return [`${path} should be a list`];
    return value.flatMap((v, i) => conforms(v, spec[0], `${path}[${i}]`));
  }
  if (!isRec(value)) return [`${path} should be an object`];
  return Object.entries(spec).flatMap(([k, s]) => conforms(value[k], s, `${path}.${k}`));
}

/** Keys the backend sends under `path` that the TS type does not declare. */
export function undeclaredKeys(value: Record<string, unknown>, declared: string[]): string[] {
  return Object.keys(value).filter((k) => !declared.includes(k));
}
