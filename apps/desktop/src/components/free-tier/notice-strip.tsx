import { useStore } from '@nanostores/react'
import { useEffect, useId } from 'react'

import { claimFreeTierNotice, freeTierNoticeClaim, releaseFreeTierNotice } from '@/store/free-tier'

/**
 * Which mounted composer gets to paint a one-per-window offer. Several can be
 * on screen at once (split zones, a popout mid-dock); the first to mount claims
 * it and the rest report false, so one offer never paints N times. The CALLER
 * asks, so a non-owning stack adds no empty row to its card.
 *
 * The claim atom is shared with the (now retired) free-tier notice so the
 * usage-stats offer still gets a single owner for the whole window.
 */
export function useFreeTierNoticeOwner(): boolean {
  const id = useId()
  const claim = useStore(freeTierNoticeClaim())

  useEffect(() => {
    claimFreeTierNotice(id)

    return () => releaseFreeTierNotice(id)
  }, [id])

  // When the owner unmounts it releases the claim; a composer still mounted takes it over,
  // so the offer does not vanish until some later mount.
  useEffect(() => {
    if (claim === null) {
      claimFreeTierNotice(id)
    }
  }, [claim, id])

  return claim === id
}
