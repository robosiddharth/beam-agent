import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { Wordmark } from './wordmark'

describe('Wordmark', () => {
  it('renders with constrained max width, modern tracking, and watermark styling', () => {
    const { container } = render(<Wordmark text="BEAM" />)
    const p = container.querySelector('p.wordmark')
    expect(p).toBeTruthy()
    expect(p?.className).toContain('fit-text')
    expect(p?.className).toContain('max-w-[380px]')
    expect(p?.className).toContain('tracking-[0.07em]')
    expect(p?.className).not.toContain('mix-blend-plus-lighter')
    expect(p?.className).not.toContain('dark:text-foreground/90')
    expect(p?.getAttribute('aria-label')).toBe('BEAM')
    expect(p?.getAttribute('style')).toContain('calc(100% - 1rem)')
  })
})
