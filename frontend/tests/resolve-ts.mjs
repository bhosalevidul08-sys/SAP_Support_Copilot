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
    try {
      return await next(`${specifier}.ts`, context)
    } catch {
      // Not a TypeScript module; let the default resolver report the real error.
    }
  }
  return next(specifier, context)
}
