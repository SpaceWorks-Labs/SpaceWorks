import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Link } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DirtySaveBar } from './DirtySaveBar'
import { guardedRouter } from '../../../test/guardedRouter'
import { hasUnsavedWork } from '../../../lib/unsavedWork'

const base = { dirty: true, pending: false, onSave: vi.fn(), onDiscard: vi.fn() }
afterEach(() => { vi.restoreAllMocks(); vi.clearAllMocks() })

describe('DirtySaveBar', () => {
  it('renders nothing while clean, idle and error-free', () => {
    const { container } = render(<DirtySaveBar {...base} dirty={false} />)
    expect(container.textContent).toBe('')
  })

  it('offers Save and Discard when dirty and routes each click', () => {
    render(<DirtySaveBar {...base} />)
    expect(screen.getByText('You have unsaved changes.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    fireEvent.click(screen.getByRole('button', { name: 'Discard' }))
    expect(base.onSave).toHaveBeenCalledOnce()
    expect(base.onDiscard).toHaveBeenCalledOnce()
  })

  it('disables both buttons and says Saving while pending', () => {
    render(<DirtySaveBar {...base} pending />)
    expect(screen.getByText('Saving changes…')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Discard' })).toBeDisabled()
  })

  it('blocks Save (but not Discard) when blocked, and shows an error even if clean', () => {
    const { rerender } = render(<DirtySaveBar {...base} blocked />)
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Discard' })).toBeEnabled()
    rerender(<DirtySaveBar {...base} dirty={false} error="Version conflict." />)
    expect(screen.getByRole('alert').textContent).toBe('Version conflict.')
  })

  it('guards link navigation while dirty: cancel keeps the page, confirm lets it through', async () => {
    const { router, ui } = guardedRouter(<><DirtySaveBar {...base} /><Link to="/elsewhere">Away</Link></>, ['/edit'])
    render(ui)
    fireEvent.click(screen.getByText('Away'))
    fireEvent.click(await screen.findByRole('button', { name: 'Keep editing' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(router.state.location.pathname).toBe('/edit')
    fireEvent.click(screen.getByText('Away'))
    fireEvent.click(await screen.findByRole('button', { name: 'Leave page' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/elsewhere'))
  })

  it('does not guard links or unload once clean, and removes the guard on unmount', async () => {
    const unload = () => { const event = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(event); return event.defaultPrevented }
    const { router, ui } = guardedRouter(<><DirtySaveBar {...base} dirty={false} /><Link to="/elsewhere">Away</Link></>, ['/edit'])
    const clean = render(ui)
    expect(unload()).toBe(false)
    fireEvent.click(screen.getByText('Away'))
    await waitFor(() => expect(router.state.location.pathname).toBe('/elsewhere'))
    expect(screen.queryByRole('dialog')).toBeNull()
    clean.unmount()
    // "Leave page" in the test before this one counts for 500 ms (leave-guard F2).
    await new Promise(resolve => setTimeout(resolve, 520))
    const { unmount } = render(<DirtySaveBar {...base} />)
    expect(unload()).toBe(true)
    unmount()
    expect(unload()).toBe(false)
  })

  it('counts as unsaved work only while dirty, so leaving the page asks', () => {
    const { rerender, unmount } = render(<DirtySaveBar {...base} dirty={false} />)
    expect(hasUnsavedWork()).toBe(false)
    rerender(<DirtySaveBar {...base} />)
    expect(hasUnsavedWork()).toBe(true)
    unmount()
    expect(hasUnsavedWork()).toBe(false)
  })
})
