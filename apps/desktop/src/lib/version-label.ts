/**
 * The one short form every surface names a version by: `<release>+<distance>`
 * (`0.21.5+1913`), matching `beam --version` minus its commit. The commit
 * (`.g<sha>`, `.dirty`) is build metadata the expanded version details show in
 * full; in a label it only adds noise. Callers own the `v` prefix, which the
 * localized copy already carries.
 */
export function shortVersion(version: string): string {
  const label = version
    .replace(/^v/, '')
    // The commit rides on the distance (`+1913.gf83a9e9`) when the install
    // counts one; a bare `+git.<sha>` is the same fact for a version with no
    // distance.
    .replace(/(\+\d+)\.g[0-9a-f]+(?:\.dirty)?$/i, '$1')
    .replace(/\+git\.[0-9a-f]+$/i, '')
    // `.dirty` is a build-tree flag, never part of a release identity. Last,
    // so it comes off whatever suffix it was attached to (`0.1.0-alpha.dirty`
    // → `0.1.0-alpha`).
    .replace(/\.dirty$/i, '')

  // An untagged checkout has no release to name: `git.<sha>` is a build
  // marker, not a version. Answering '' lets the caller fall back to the
  // commit (or hide the row) instead of minting `vgit.435d268`.
  return /^\+?git\.[0-9a-f]+$/i.test(label) ? '' : label
}
