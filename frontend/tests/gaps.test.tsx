// FORK: gap report, reuse list, and the settings for essentials and stores.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { NextIntlClientProvider } from 'next-intl'
import type { ReactElement } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import GapsPage from '@/app/dashboard/gaps/page'
import ShoppingSettingsPage from '@/app/dashboard/settings/shopping/page'
import { api } from '@/lib/api'
import type { Gap, GapReport, ReuseList } from '@/lib/hooks/use-gaps'
import { createQueryClient } from '@/lib/query-client'
import { emptyApiGet } from './api-mocks'

vi.unmock('next-intl')
vi.mock('@/lib/api', async () => ({
  ...(await vi.importActual('@/lib/api')),
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  setAccessToken: vi.fn(),
}))

const messagesFor = (locale: string) =>
  Object.fromEntries(
    ['wardrobe', 'constants', 'common', 'errors', 'laundry'].map((ns) => [
      ns,
      JSON.parse(readFileSync(resolve(__dirname, '..', 'messages', locale, `${ns}.json`), 'utf8')),
    ]),
  )

function show(ui: ReactElement, locale = 'en') {
  return render(
    <QueryClientProvider client={createQueryClient(() => 'error')}>
      <NextIntlClientProvider locale={locale} messages={messagesFor(locale)}>
        {ui}
      </NextIntlClientProvider>
    </QueryClientProvider>,
  )
}

function gap(fields: Partial<Gap>): Gap {
  return {
    key: 'essential:beige-chinos', source: 'essential', kind: 'clothes', name: 'Beige chinos',
    type: 'pants', color: 'beige', color_name: null, outfits: 14,
    by_occasion: { office: 6, date: 8 }, avoid_color: false,
    links: [
      { key: 'zalando', name: 'Zalando', country: 'DE', url: 'https://www.zalando.de/?q=x' },
      { key: 'myntra', name: 'Myntra', country: 'IN', url: 'https://www.myntra.com/x' },
    ],
    ...fields,
  }
}

const REPORT: GapReport = {
  region: 'DE', item_count: 3, has_palette: false, coverage_min: 5,
  occasions: [
    { key: 'daily', name: 'Daily', outfits: 35, is_low: false, has_shoes: false },
    { key: 'office', name: 'Office', outfits: 0, is_low: true, has_shoes: false },
  ],
  gaps: [
    gap({}),
    gap({ key: 'essential:white-sneakers', name: 'White sneakers', kind: 'shoes', outfits: 35 }),
    gap({ key: 'palette:knitwear:orange', source: 'palette', name: 'Knitwear', color_name: 'Terracotta', outfits: 0 }),
    gap({ key: 'essential:brown-belt', name: 'Brown belt', kind: 'accessory', outfits: null, by_occasion: {} }),
  ],
}

const ITEM = {
  id: 'i1', type: 't-shirt', name: 'Red tee', colors: ['red'], primary_color: 'red',
  tags: { colors: [], style: [], season: [] }, additional_images: [],
}
const REUSE = {
  snooze_days: 90,
  candidates: [
    {
      item: ITEM, outfits: 0, idle_days: null, avoid_color: true,
      rescue: [{ key: 'essential:beige-chinos', source: 'essential', name: 'Beige chinos', color_name: null, outfits: 2 }],
    },
  ],
  sent: [{ ...ITEM, id: 'i2', name: 'Old polo' }],
} as unknown as ReuseList

const ESSENTIAL = {
  key: 'white-shirt', name: 'White shirt', types: ['shirt'], subtype: null, colors: ['white'],
  pattern: null, formality: 'business-casual', position: 0, is_active: true,
}
const STORE = {
  key: 'zalando', name: 'Zalando', country: 'DE', search_url: 'https://www.zalando.de/?q={query}',
  categories: ['western'], position: 0, is_active: true,
}

let responses: Record<string, unknown>
beforeEach(() => {
  vi.clearAllMocks()
  responses = { '/wardrobe-gaps': REPORT, '/reuse': REUSE, '/essentials': [ESSENTIAL], '/stores': [STORE] }
  vi.mocked(api.get).mockImplementation(async (url: string) => responses[url] ?? emptyApiGet(url))
  vi.mocked(api.post).mockResolvedValue({})
  vi.mocked(api.patch).mockResolvedValue({})
  vi.mocked(api.delete).mockResolvedValue(undefined)
})

describe('what is missing', () => {
  it('shows the numbers, flags thin occasions and names missing shoes', async () => {
    show(<GapsPage />)
    const office = (await screen.findByText('Office')).closest('li')!
    expect(within(office).getByText('0')).toBeInTheDocument()
    expect(within(office).getByText('too few')).toBeInTheDocument()
    expect(within(screen.getByText('Daily').closest('li')!).queryByText('too few')).toBeNull()
    expect(screen.getByText(/no matching shoes for: Daily/)).toBeInTheDocument()
  })

  it('says what each purchase brings', async () => {
    show(<GapsPage />)
    expect(await screen.findByText('+14 outfits')).toBeInTheDocument()
    expect(screen.getAllByText('Date 8, Office 6').length).toBeGreaterThan(0)
    expect(screen.getByText('Completes 35 outfits')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Knitwear in Terracotta' })).toBeInTheDocument()
    expect(screen.getByText(/Makes no outfit yet/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'confirm your body profile' })).toHaveAttribute(
      'href', '/dashboard/profile',
    )
  })

  it('links to the shops of the active region and can switch', async () => {
    show(<GapsPage />)
    const shops = await screen.findByRole('list', { name: 'Shops for Beige chinos' })
    const link = within(shops).getByRole('link', { name: 'Zalando' })
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    expect(within(shops).queryByText('Myntra')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'India' }))
    expect(within(shops).getByRole('link', { name: 'Myntra' })).toBeInTheDocument()
  })

  it('starts with India once the region is India', async () => {
    responses['/wardrobe-gaps'] = { ...REPORT, region: 'IN' }
    show(<GapsPage />)
    const buttons = within(await screen.findByRole('group', { name: 'Shops' })).getAllByRole('button')
    expect(buttons.map((button) => button.textContent)).toEqual(['India', 'Germany'])
    expect(buttons[0]).toHaveAttribute('aria-pressed', 'true')
  })

  it('folds a long list', async () => {
    const gaps = Array.from({ length: 12 }, (_, n) => gap({ key: `essential:${n}`, name: `Piece ${n}` }))
    responses['/wardrobe-gaps'] = { ...REPORT, gaps }
    show(<GapsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Show all 12' }))
    expect(screen.getByRole('heading', { name: 'Piece 11' })).toBeInTheDocument()
  })

  it('says so when the report fails', async () => {
    vi.mocked(api.get).mockRejectedValue(new Error('down'))
    show(<GapsPage />)
    expect(await screen.findByText('Could not work out the report.', {}, { timeout: 5000 })).toBeInTheDocument()
  }, 8000)

  it('works in German', async () => {
    show(<GapsPage />, 'de')
    expect(await screen.findByText('Vervollständigt 35 Outfits')).toBeInTheDocument()
  })
})

describe('reuse', () => {
  const openTab = async () => {
    show(<GapsPage />)
    // Radix tabs open on mouse down.
    fireEvent.mouseDown(await screen.findByRole('tab', { name: 'Reuse (1)' }))
  }

  it('gives the reasons and what would save the item', async () => {
    await openTab()
    expect(screen.getByText('Matches nothing you own')).toBeInTheDocument()
    expect(screen.getByText('Never worn')).toBeInTheDocument()
    expect(screen.getByText('A colour on your list to avoid')).toBeInTheDocument()
    expect(screen.getByText(/buy: Beige chinos \(2 outfits\)/)).toBeInTheDocument()
    expect(api.post).not.toHaveBeenCalled()
  })

  it.each([
    ['Keep Red tee', '/reuse/i1/keep'],
    ['Send Red tee for reuse', '/reuse/i1/send'],
    ['Take back Old polo', '/reuse/i2/restore'],
  ])('%s', async (name, path) => {
    await openTab()
    fireEvent.click(screen.getByRole('button', { name }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(path))
  })
})

describe('essentials and stores', () => {
  it('switches an entry off', async () => {
    show(<ShoppingSettingsPage />)
    fireEvent.click(await screen.findByRole('switch', { name: 'Use White shirt' }))
    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith('/essentials/white-shirt', { is_active: false }),
    )
  })

  it('edits an essential', async () => {
    show(<ShoppingSettingsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Edit White shirt' }))
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Oxford shirt' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith('/essentials/white-shirt', {
        name: 'Oxford shirt', types: ['shirt'], subtype: null, colors: ['white'],
        pattern: null, formality: 'business-casual',
      }),
    )
  })

  it('adds a store only with a usable address', async () => {
    show(<ShoppingSettingsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Add to Stores' }))
    const save = screen.getByRole('button', { name: 'Save' })
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Breuninger' } })
    const address = screen.getByLabelText('Search address')
    fireEvent.change(address, { target: { value: 'https://example.de/?q=shirt' } })
    expect(save).toBeDisabled()
    fireEvent.change(address, { target: { value: 'https://example.de/?q={query}' } })
    fireEvent.click(save)
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/stores', {
        name: 'Breuninger', country: 'DE', search_url: 'https://example.de/?q={query}', categories: ['western'],
      }),
    )
  })

  it('asks before deleting', async () => {
    show(<ShoppingSettingsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Edit Zalando' }))
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    expect(api.delete).not.toHaveBeenCalled()
    fireEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/stores/zalando'))
  })
})
