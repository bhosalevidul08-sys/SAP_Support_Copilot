import { readFile } from 'node:fs/promises'
import ts from 'typescript'

/**
 * Resolve the project's extensionless relative imports when `node --test` runs
 * a `.ts` file directly.
 *
 * `src/` is written for Vite's bundler resolution (`import './metrics'`), which
 * Node's ESM resolver refuses. This hook tries `<specifier>.ts` first and falls
 * back to the default, so a pure module can be unit-tested without the source
 * adopting an extension style only the test runner needs.
 */
export async function resolve(specifier, context, next) {
  if (specifier.startsWith('.') && !/\.[cm]?[jt]sx?$/.test(specifier)) {
    for (const extension of ['ts', 'tsx']) {
      try {
        return await next(`${specifier}.${extension}`, context)
      } catch {
        // Let the default resolver report the error if neither file exists.
      }
    }
  }
  return next(specifier, context)
}

export async function load(url, context, next) {
  if (!url.endsWith('.tsx')) return next(url, context)
  const source = await readFile(new URL(url), 'utf8')
  return {
    format: 'module', shortCircuit: true,
    source: ts.transpileModule(source, {
      fileName: url,
      compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.ESNext },
    }).outputText,
  }
}
