import { expect, it, vi } from 'vitest'
import { notifySessionCleared } from '../../../lib/api/sessionContext'
import './roundDrafts'

it('removes every saved visit draft from the device on sign-out (F9)', () => {
  const deleteDatabase = vi.fn()
  vi.stubGlobal('indexedDB', { deleteDatabase })
  notifySessionCleared('person')
  expect(deleteDatabase).toHaveBeenCalledExactlyOnceWith('spaceworks-mentor-round-drafts-v1')
  vi.unstubAllGlobals()
})
