import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

/** Golden JSON written by huf/ai/knowledge/tests/test_contract_fixtures.py from the real backend functions. */
export function fixture<T = unknown>(name: string): T {
  return JSON.parse(readFileSync(resolve(__dirname, '../../../test-fixtures/contracts', `${name}.json`), 'utf8')) as T;
}
