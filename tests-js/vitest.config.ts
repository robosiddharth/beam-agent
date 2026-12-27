import { defineConfig } from 'vitest/config'

export default defineConfig({
  // Vitest wraps imported CLI modules in a function. A hashbang is valid
  // only at the beginning of a script, before the wrapper is added.
  plugins: [{
    name: 'cli-hashbang',
    enforce: 'pre',
    transform(code, id) {
      if (id.endsWith('.mjs') && code.startsWith('#!')) {
        return '//' + code.slice(2)
      }
    },
  }],
  test: {
    environment: 'node',
    include: ['**/*.test.ts', '**/*.test.mjs'],
  },
})
