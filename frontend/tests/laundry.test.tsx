// FORK: laundry page, card badges, occasion picker and the fork fields of the item dialog.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { NextIntlClientProvider } from 'next-intl'
import type { ReactElement } from 'react'
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import LaundryPage from '@/app/dashboard/laundry/page'
import OccasionSettingsPage from '@/app/dashboard/settings/occasions/page'
import WashSettingsPage from '@/app/dashboard/settings/washing/page'
import { ItemDetailDialog } from '@/components/item-detail-dialog'
import { ReviewBadge, WashBadge } from '@/components/laundry/wardrobe-badges'
import { OccasionChips } from '@/components/shared/occasion-chips'
import { api } from '@/lib/api'
import { climateLimit } from '@/lib/climate-limit'
import { diffExtra, extraFromItem } from '@/lib/item-extra'
import { createQueryClient } from '@/lib/query-client'
import type { Item } from '@/lib/types'
import { emptyApiGet } from './api-mocks'

vi.unmock('next-intl')
vi.mock('@/lib/api', async () => ({
  ...(await vi.importActual('@/lib/api')),
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  setAccessToken: vi.fn(),
}))

const messages = Object.fromEntries(
  ['wardrobe', 'constants', 'common', 'errors', 'laundry'].map((ns) => [
    ns,
    JSON.parse(readFileSync(resolve(__dirname, '..', 'messages', 'en', `${ns}.json`), 'utf8')),
  ]),
)

function show(ui: ReactElement) {
  return render(
    <QueryClientProvider client={createQueryClient(() => 'error')}>
      <NextIntlClientProvider locale="en" messages={messages}>
        {ui}
      </NextIntlClientProvider>
    </QueryClientProvider>,
  )
}

function item(id: string, fields: Partial<Item> = {}): Item {
  return {
    id,
    user_id: 'u1',
    type: 'shirt',
    name: `Shirt ${id}`,
    favorite: false,
    image_path: 'x.jpg',
    image_url: '/x.jpg',
    tags: { colors: ['navy'], primary_color: 'navy', style: [], season: [] },
    colors: ['navy'],
    primary_color: 'navy',
    status: 'ready',
    ai_processed: true,
    tagging_status: 'tagged',
    wear_count: 0,
    suggestion_count: 0,
    acceptance_count: 0,
    wears_since_wash: 3,
    needs_wash: true,
    effective_wash_interval: 3,
    wash_limit: 3,
    wears_left: 0,
    wardrobe_status: 'laundry',
    additional_images: [],
    is_archived: false,
    created_at: '2026-10-01T00:00:00Z',
    updated_at: '2026-10-01T00:00:00Z',
    ...fields,
  }
}

const HALDI = {
  key: 'haldi', name: 'Haldi', parent: 'special_function', formality_min: 2, formality_max: 3,
  allowed_categories: ['ethnic_top', 'top'], preferred_categories: ['ethnic_top'], excluded_types: ['shorts'],
  preferred_color_families: ['yellow'], avoid_color_families: [], notes: 'Yellow', position: 7, is_active: true,
}

function serve(replies: Record<string, unknown>) {
  vi.mocked(api.get).mockImplementation(async (url: string) => replies[url] ?? emptyApiGet(url))
}

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn()
  Element.prototype.hasPointerCapture = vi.fn(() => false)
})
beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.post).mockResolvedValue({ updated: 1 })
  vi.mocked(api.patch).mockResolvedValue({})
})

describe('laundry page', () => {
  const blazer = item('c', { type: 'blazer', name: 'Blazer', wardrobe_status: 'dry_clean' })

  it('groups the basket and washes a single item', async () => {
    serve({ '/laundry': { laundry: [item('a'), item('b')], dry_clean: [blazer] } })
    show(<LaundryPage />)
    const dryClean = await screen.findByRole('region', { name: 'Dry clean' })
    expect(within(dryClean).getByText('Blazer')).toBeInTheDocument()
    fireEvent.click(within(dryClean).getByRole('button', { name: 'Washed' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/laundry/wash', { item_ids: ['c'] }))
  })

  it('washes everything that is selected', async () => {
    serve({ '/laundry': { laundry: [item('a'), item('b')], dry_clean: [blazer] } })
    show(<LaundryPage />)
    fireEvent.click(await screen.findByRole('checkbox', { name: 'Select all' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select Shirt b' }))
    fireEvent.click(screen.getByRole('button', { name: 'Mark 2 as washed' }))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/laundry/wash', { item_ids: ['a', 'c'] }),
    )
  })

  it('says so when there is nothing to wash', async () => {
    serve({ '/laundry': { laundry: [], dry_clean: [] } })
    show(<LaundryPage />)
    expect(await screen.findByText('Nothing to wash.')).toBeInTheDocument()
  })
})

describe('card badges', () => {
  it.each([
    [{ wardrobe_status: 'worn', wears_left: 1 }, '1 wear left'],
    [{ wardrobe_status: 'clean', wears_left: 3 }, '3 wears left'],
    [{ wardrobe_status: 'laundry' }, 'In laundry'],
    [{ wardrobe_status: 'dry_clean' }, 'Dry clean'],
  ] as [Partial<Item>, string][])('shows %o as "%s"', (fields, text) => {
    show(<WashBadge item={item('a', fields)} />)
    expect(screen.getByText(text)).toBeInTheDocument()
  })

  it('shows nothing for an item that is never washed automatically', () => {
    const { container } = show(<WashBadge item={item('a', { wardrobe_status: 'worn', wears_left: null })} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('flags an item only once its analysis is done', () => {
    show(<ReviewBadge item={item('a', { needs_review: true })} />)
    show(<ReviewBadge item={item('b', { needs_review: true, status: 'processing' })} />)
    expect(screen.getAllByText('Needs review')).toHaveLength(1)
  })
})

describe('occasions', () => {
  it('leaves switched-off occasions out of the picker but keeps the selected one', async () => {
    serve({ '/occasions': [{ ...HALDI, is_active: false }, { ...HALDI, key: 'puja', is_active: false }] })
    show(<OccasionChips selected="puja" onSelect={() => {}} />)
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Haldi' })).toBeNull())
    expect(screen.getByRole('button', { name: 'Puja / Festival' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Wedding' })).toBeInTheDocument()
  })

  it('saves edited rules and drops a preferred category that is no longer allowed', async () => {
    serve({ '/occasions': [HALDI] })
    show(<OccasionSettingsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Edit Haldi' }))
    fireEvent.click(
      within(screen.getByRole('group', { name: 'Allowed categories' })).getByRole('button', { name: 'Ethnic top' }),
    )
    fireEvent.click(
      within(screen.getByRole('group', { name: 'Preferred colours' })).getByRole('button', { name: 'White' }),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith(
        '/occasions/haldi',
        expect.objectContaining({
          allowed_categories: ['top'],
          preferred_categories: [],
          preferred_color_families: ['yellow', 'white'],
        }),
      ),
    )
  })
})

describe('wash settings', () => {
  it('rounds like the server', () => {
    expect([0, 1, 2, 3, 4, 5, 10].map((n) => climateLimit(n, 0.6))).toEqual([0, 1, 1, 2, 2, 3, 6])
    expect(climateLimit(5, 0.5)).toBe(3)
    expect(climateLimit(3, 1.15)).toBe(3)
  })

  it('saves a valid limit and ignores an invalid one', async () => {
    serve({
      '/wash-rules': [{ id: 4, category: null, type: 'shirt', subtype: null, wear_limit: 3, care: 'machine' }],
      '/wardrobe-settings': { region: 'DE', climates: [{ key: 'temperate', region: 'DE', multiplier: 1 }] },
    })
    show(<WashSettingsPage />)
    const limit = await screen.findByRole('spinbutton', { name: 'Wears for Shirt' })
    for (const bad of ['-1', '', '2.5']) {
      fireEvent.change(limit, { target: { value: bad } })
      fireEvent.blur(limit)
    }
    expect(api.patch).not.toHaveBeenCalled()
    fireEvent.change(limit, { target: { value: '0' } })
    fireEvent.blur(limit)
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/wash-rules/4', { wear_limit: 0 }))
  })
})

describe('item dialog', () => {
  it('sends only the changed fields and marks the review as done', async () => {
    serve({})
    show(<ItemDetailDialog item={item('a', { needs_review: true, wash_interval: 5 })} open onOpenChange={() => {}} />)
    fireEvent.click(await screen.findByRole('button', { name: /^edit/i }))
    fireEvent.click(
      within(screen.getByRole('group', { name: 'Occasions' })).getByRole('button', { name: 'Office' }),
    )
    fireEvent.change(screen.getByPlaceholderText('From the rules: 3'), { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith('/items/a', {
        occasions: ['office'],
        wash_interval: null,
        needs_review: false,
      }),
    )
  })

  it('confirms a review without editing and sends an item to the laundry', async () => {
    serve({})
    show(
      <ItemDetailDialog
        item={item('a', { needs_review: true, wardrobe_status: 'worn', wears_since_wash: 1, wears_left: 2 })}
        open
        onOpenChange={() => {}}
      />,
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Looks good' }))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/items/a', { needs_review: false }))
    fireEvent.click(screen.getByRole('button', { name: 'Send to laundry' }))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/laundry/send', { item_ids: ['a'], sent: true }),
    )
  })

  it('compares prices as numbers and can clear them', () => {
    const base = item('a', { purchase_price: '49.90' as unknown as number })
    expect(diffExtra(base, { ...extraFromItem(base), purchase_price: '49.9' })).toEqual({})
    expect(diffExtra(base, { ...extraFromItem(base), purchase_price: '' })).toEqual({ purchase_price: null })
    expect(diffExtra(base, { ...extraFromItem(base), purchase_price: '-3' })).toEqual({})
  })
})
