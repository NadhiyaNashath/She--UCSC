import { readFileSync, readdirSync } from 'node:fs';
import path from 'node:path';
import ts from 'typescript';
import * as SecureStore from 'expo-secure-store';

import { selectServices } from '../services';
import { supabaseAuth } from '../services/auth/supabaseAuth';
import { fakeAuth } from './fakes/accounts';

const sourceRoot = path.resolve(__dirname, '..');
const testRoot = path.join(sourceRoot, 'test');

function runtimeFiles(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const filename = path.join(directory, entry.name);
    if (filename === testRoot) return [];
    return entry.isDirectory() ? runtimeFiles(filename) : /\.[jt]sx?$/.test(filename) ? [filename] : [];
  });
}

describe('runtime authentication boundary', () => {
  it.each(['mock', 'api'] as const)('uses Supabase in %s data mode', (mode) => {
    expect(selectServices(mode).auth).toBe(supabaseAuth);
    expect(selectServices(mode).auth).not.toBe(fakeAuth);
  });

  it('has no runtime imports, re-exports, or dynamic loads of test-only code', () => {
    const violations: string[] = [];
    const files = [...runtimeFiles(sourceRoot), path.resolve(sourceRoot, '../App.tsx')];
    for (const filename of files) {
      const source = ts.createSourceFile(filename, readFileSync(filename, 'utf8'), ts.ScriptTarget.Latest, true);
      const visit = (node: ts.Node) => {
        let specifier: ts.Expression | undefined;
        if (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) specifier = node.moduleSpecifier;
        if (ts.isCallExpression(node) && (node.expression.kind === ts.SyntaxKind.ImportKeyword
          || (ts.isIdentifier(node.expression) && node.expression.text === 'require'))) specifier = node.arguments[0];
        if (specifier && ts.isStringLiteral(specifier)) {
          const resolved = path.resolve(path.dirname(filename), specifier.text);
          if (resolved === testRoot || resolved.startsWith(testRoot + path.sep)
            || /(?:mocks[/\\](?:accounts|demoStore)|config[/\\]demo)$/.test(resolved)) {
            violations.push(`${path.relative(sourceRoot, filename)}: ${specifier.text}`);
          }
        }
        ts.forEachChild(node, visit);
      };
      visit(source);
    }
    expect(violations).toEqual([]);
  });

  it('keeps fake signup sessionless and persists no passwords or NICs', async () => {
    const password = 'Fictional123';
    const nic = '955501234V';
    const writes = jest.mocked(SecureStore.setItemAsync);
    writes.mockClear();
    await expect(fakeAuth.signUp({ name: undefined, email: 'fixture@example.invalid', password,
      confirmPassword: password, nic })).resolves.toBeNull();
    await expect(fakeAuth.getSession()).resolves.toBeNull();
    await fakeAuth.logIn({ email: 'fixture@example.invalid', password });
    await expect(fakeAuth.getSession()).resolves.toMatchObject({ email: 'fixture@example.invalid' });
    expect(writes).toHaveBeenCalled();
    for (const [key, value] of writes.mock.calls) {
      expect(key).toMatch(/^safestep\.test\./);
      expect(value).not.toContain(password);
      expect(value).not.toContain(nic);
      expect(value).not.toContain('confirmPassword');
    }
  });
});
