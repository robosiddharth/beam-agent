import { describe, expect, it } from 'vitest'

import { describeDestination, destinationKind, sanitizeDestinationHost } from './privacy-destination'

describe('privacy destination helpers', () => {
  it('remote endpoint shows hostname only, strips credentials/query/fragment', () => {
    expect(sanitizeDestinationHost('https://user:secret@api.example.com:8443/v1?token=abc#frag')).toBe(
      'api.example.com'
    )
    expect(describeDestination('https://api.example.com/v1?token=abc', 'OpenAI')).toBe('api.example.com')
  })

  it('loopback is local, not remote', () => {
    expect(destinationKind('http://127.0.0.1:8000/v1')).toBe('local')
    expect(describeDestination('http://localhost:8000/v1')).toBe('a local endpoint on this machine')
  })

  it('custom endpoint handled', () => {
    expect(destinationKind('https://myhost.example/v1')).toBe('remote')
    expect(sanitizeDestinationHost('https://myhost.example/v1')).toBe('myhost.example')
  })

  it('unknown or invalid falls back without inventing a host', () => {
    expect(destinationKind(null)).toBe('unknown')
    expect(describeDestination(null, 'OpenAI')).toContain('the endpoint you configured')
    expect(describeDestination(undefined)).toBe('the endpoint you configured')
    expect(sanitizeDestinationHost('not-a-url')).toBe('')
    expect(sanitizeDestinationHost('ftp://api.example.com/x')).toBe('')
  })

  it('never exposes path, query, or token in output', () => {
    const out = describeDestination('https://api.example.com/v1/chat?token=supersecret#sec', 'X')
    expect(out).not.toContain('supersecret')
    expect(out).not.toContain('/v1/chat')
    expect(out).not.toContain('#')
  })
})
