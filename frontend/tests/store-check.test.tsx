// FORK: the in-store check.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { NextIntlClientProvider } from 'next-intl'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import CheckPage from '@/app/dashboard/check/page'
import { api } from '@/lib/api'
import type { CheckResult, PriceSearchState, PriceSearchView, StoreCheck } from '@/lib/hooks/use-store-checks'
import { createQueryClient } from '@/lib/query-client'
import { emptyApiGet } from './api-mocks'

vi.unmock('next-intl')
vi.mock('@/lib/api', async () => ({
  ...(await vi.importActual('@/lib/api')),
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  setAccessToken: vi.fn(),
}))

const RESULT: CheckResult = {
  verdict: 'buy',
  reasons: [
    { code: 'outfits', good: true, count: 12, text: null },
    { code: 'fit_bad', good: false, count: null, text: 'Oversized tops hide the waist.' },
    { code: 'nothing_like_it', good: null, count: null, text: null },
  ],
  duplicates: [], outfits: 12, by_occasion: { office: 4, date: 8 }, palette: 'neutral',
  fit: [{ advice: 'Oversized tops hide the waist.', good: false }],
  gaps: [{ key: 'essential:beige-chinos', source: 'essential', name: 'Beige chinos', color_name: null }],
  wears_per_year: 50, cost_per_wear: 1.2,
}

const check = (fields: Partial<StoreCheck> = {}): StoreCheck => ({
  id: 'c1', created_at: '2026-12-19T12:00:00Z', shows_me: false, price: 60, currency: 'EUR', size: null,
  status: 'done', error: null, engine: 'local',
  tags: { type: 'pants', primary_color: 'beige', pattern: 'solid', formality: null, fit: 'slim' },
  result: RESULT, item_id: null, outcome: 'open', outcome_reason: null, outcome_note: null, ...fields,
})

const unread = (fields: Partial<StoreCheck> = {}) =>
  check({
    status: 'needs_tags', engine: null, result: null, error: { code: 'AI_UNREACHABLE', params: {} },
    tags: { type: null, primary_color: null, pattern: null, formality: null, fit: null }, ...fields,
  })

let checks: StoreCheck[]
let sent: { url: string; body: FormData | undefined }[]
let answer: StoreCheck
let prices: PriceSearchState | null

beforeEach(() => {
  vi.clearAllMocks()
  checks = []
  sent = []
  answer = check()
  prices = null
  vi.mocked(api.get).mockImplementation(async (url: string, options?: { params?: Record<string, string> }) => {
    if (url === '/store-checks') {
      const outcome = options?.params?.outcome
      return outcome ? checks.filter((c) => c.outcome === outcome) : checks
    }
    if (url.endsWith('/price-search') && prices) return prices
    return emptyApiGet(url)
  })
  vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
    if (init.method !== 'POST') return new Response(new Blob(['x']))
    sent.push({ url, body: init.body as FormData | undefined })
    checks = [answer]
    return Response.json(answer)
  }))
  URL.createObjectURL = vi.fn(() => 'blob:x')
  URL.revokeObjectURL = vi.fn()
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo
})

function show(locale = 'en') {
  const messages = Object.fromEntries(
    ['constants', 'common', 'errors', 'laundry'].map((ns) => [
      ns,
      JSON.parse(readFileSync(resolve(__dirname, '..', 'messages', locale, `${ns}.json`), 'utf8')),
    ]),
  )
  return render(
    <QueryClientProvider client={createQueryClient(() => 'error')}>
      <NextIntlClientProvider locale={locale} messages={messages}>
        <CheckPage />
      </NextIntlClientProvider>
    </QueryClientProvider>,
  )
}

const pick = (label = 'Take a photo') =>
  fireEvent.change(screen.getByLabelText(label), {
    target: { files: [new File(['x'], 'shop.jpg', { type: 'image/jpeg' })] },
  })

async function open(value: StoreCheck, name: RegExp) {
  checks = [value]
  show()
  fireEvent.click(await screen.findByRole('button', { name }))
}

describe('a new check', () => {
  it('explains the switch before the photo is sent, and sends the switch', async () => {
    answer = check({ status: 'reading', result: null })
    show()
    pick()
    expect(sent).toEqual([])
    expect(screen.getByText(/Turn this on for mirror photos/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('switch', { name: "I'm in this photo" }))
    expect(screen.getByText(/never becomes the wardrobe photo/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Price in € (optional)'), { target: { value: '59,90' } })
    fireEvent.click(screen.getByRole('button', { name: 'Check it' }))
    expect(await screen.findByText(/Looking at the photo/)).toBeInTheDocument()
    expect(sent[0].url).toBe('/api/v1/store-checks')
    expect(sent[0].body!.get('shows_me')).toBe('true')
    expect(sent[0].body!.get('price')).toBe('59.90')
  })

  it('asks again for every photo', () => {
    show()
    pick()
    fireEvent.click(screen.getByRole('switch'))
    pick('Take another')
    expect(screen.getByRole('switch')).not.toBeChecked()
  })

  it('does not send a price that is no number', () => {
    show()
    pick()
    fireEvent.change(screen.getByLabelText('Price in € (optional)'), { target: { value: 'cheap' } })
    expect(screen.getByRole('button', { name: 'Check it' })).toBeDisabled()
  })
})

describe('the verdict', () => {
  it('shows the reasons, the engine and the numbers', async () => {
    await open(check(), /Buy/)
    expect(screen.getByText('Read by your Mac, judged by the rules')).toBeInTheDocument()
    expect(screen.getByText('Makes 12 new outfits possible.')).toBeInTheDocument()
    const against = screen.getAllByText('Oversized tops hide the waist.')[0].closest('li')!
    expect(within(against).getByText('Against:')).toBeInTheDocument()
    expect(screen.getByText('Date 8, Office 4')).toBeInTheDocument()
    expect(screen.getByText('Beige chinos')).toBeInTheDocument()
    expect(screen.getByText('About €1.20: €60.00 over 50 wears a year')).toBeInTheDocument()
  })

  it('adds the item without a second photo', async () => {
    await open(check(), /Buy/)
    answer = check({ item_id: 'i1' })
    fireEvent.click(screen.getByRole('button', { name: 'Bought it, add to wardrobe' }))
    expect(await screen.findByRole('link', { name: 'See it in your wardrobe' })).toHaveAttribute(
      'href', '/dashboard/wardrobe?item=i1',
    )
    expect(sent).toEqual([{ url: '/api/v1/store-checks/c1/buy', body: undefined }])
  })

  it('wants another photo when the user is in this one', async () => {
    await open(check({ shows_me: true, engine: 'local' }), /Buy/)
    expect(screen.queryByRole('button', { name: 'Bought it, add to wardrobe' })).toBeNull()
    answer = check({ shows_me: true, item_id: 'i1' })
    pick('Bought it, add with a new photo')
    await waitFor(() => expect(sent[0]?.body?.get('image')).toBeInstanceOf(File))
  })

  it('is there in German', async () => {
    checks = [check({ result: { ...RESULT, verdict: 'skip' } })]
    show('de')
    expect(await screen.findByText('Lassen')).toBeInTheDocument()
  })
})

describe('no AI', () => {
  it('asks what the item is and sends the answer', async () => {
    await open(unread({ tags: { type: 'pants', primary_color: 'beige', pattern: null, formality: null, fit: null } }), /Needs your help/)
    expect(screen.getByText(/Your Mac is off or asleep/)).toBeInTheDocument()
    vi.mocked(api.patch).mockResolvedValue(check({ engine: 'rules' }))
    fireEvent.click(screen.getByRole('button', { name: 'Get the verdict' }))
    expect(await screen.findByText('Described by you, judged by the rules')).toBeInTheDocument()
    expect(api.patch).toHaveBeenCalledWith('/store-checks/c1', {
      tags: { type: 'pants', primary_color: 'beige', pattern: null, formality: null, fit: null },
    })
  })

  it('needs type and colour', async () => {
    await open(unread({ shows_me: true }), /Needs your help/)
    expect(screen.getByRole('button', { name: 'Get the verdict' })).toBeDisabled()
  })
})

describe('what became of it', () => {
  it('keeps a check that was not bought, with the reason', async () => {
    await open(check(), /Buy/)
    fireEvent.click(screen.getByRole('button', { name: "Didn't buy" }))
    fireEvent.click(screen.getByRole('radio', { name: 'Other' }))
    fireEvent.change(screen.getByLabelText('What was it?'), { target: { value: 'wrong shade' } })
    vi.mocked(api.post).mockResolvedValue(
      check({ outcome: 'not_bought', outcome_reason: 'other', outcome_note: 'wrong shade' }),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Save as not bought' }))
    expect(await screen.findByText("You didn't buy this")).toBeInTheDocument()
    expect(screen.getByText('Other: wrong shade')).toBeInTheDocument()
    expect(api.post).toHaveBeenCalledWith('/store-checks/c1/outcome', {
      outcome: 'not_bought', reason: 'other', note: 'wrong shade',
    })
    // It can still be bought.
    expect(screen.getByRole('button', { name: 'Bought it, add to wardrobe' })).toBeInTheDocument()
  })

  it('asks before cancelling, then deletes', async () => {
    await open(check(), /Buy/)
    fireEvent.click(screen.getByRole('button', { name: 'Cancel this check' }))
    expect(await screen.findByText('The check and its photo are deleted for good.')).toBeInTheDocument()
    expect(api.delete).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Delete check' }))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/store-checks/c1'))
  })

  it('filters the history by outcome', async () => {
    checks = [
      check({ id: 'a', tags: { ...check().tags, primary_color: 'navy' } }),
      check({ id: 'b', outcome: 'bought', item_id: 'i1' }),
      check({ id: 'c', outcome: 'not_bought', tags: { ...check().tags, type: 'shirt' } }),
    ]
    show()
    const list = await screen.findByRole('list')
    expect(within(list).getAllByRole('button')).toHaveLength(3)
    expect(within(list).getByText('Not bought')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('radio', { name: 'Bought' }))
    await waitFor(() => expect(within(screen.getByRole('list')).getAllByRole('button')).toHaveLength(1))
    expect(api.get).toHaveBeenCalledWith('/store-checks', { params: { outcome: 'bought' } })
  })
})

describe('the price', () => {
  it('can be added after the verdict', async () => {
    await open(check({ price: null }), /Buy/)
    fireEvent.click(screen.getByRole('button', { name: 'Add price' }))
    fireEvent.change(screen.getByLabelText('Price in €'), { target: { value: '49,95' } })
    vi.mocked(api.patch).mockResolvedValue(check({ price: 49.95 }))
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('€49.95')).toBeInTheDocument()
    expect(api.patch).toHaveBeenCalledWith('/store-checks/c1', { price: '49.95' })
  })
})

const offer = (store: string, price: number, trusted: boolean) => ({
  title: `Chinos at ${store}`, store, price, currency: 'EUR', link: `https://shop.example/${store}`,
  thumbnail: null, trusted,
})

const FOUND: PriceSearchView = {
  phrase: 'beige chinos', country: 'DE', currency: 'EUR', searched_at: '2026-12-23T10:00:00Z',
  from_cache: false, trusted: [offer('Zalando', 29.99, true)], others: [offer('Some Shop', 19.99, false)],
  dropped: 1, your_price: 60, cheaper: 2, cheapest: 19.99,
}

describe('find it cheaper online', () => {
  it('is hidden without a key on the server', async () => {
    prices = { available: false, suggested: 'x', needs_own_words: false, last: null }
    await open(check(), /Buy/)
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/store-checks/c1/price-search'))
    expect(screen.queryByRole('button', { name: 'Find it cheaper online' })).toBeNull()
  })

  it('searches the words shown, and compares with my price', async () => {
    prices = { available: true, suggested: 'Herren Chino beige', needs_own_words: false, last: null }
    await open(check(), /Buy/)
    fireEvent.click(await screen.findByRole('button', { name: 'Find it cheaper online' }))
    expect(screen.getByLabelText('Search words')).toHaveValue('Herren Chino beige')
    vi.mocked(api.post).mockResolvedValue(FOUND)
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))
    expect(await screen.findByText('2 cheaper than your €60.00, from €19.99')).toBeInTheDocument()
    expect(api.post).toHaveBeenCalledWith('/store-checks/c1/price-search', { phrase: 'Herren Chino beige' })
    expect(screen.getByText('Chinos at Zalando').closest('a')).toHaveAttribute('rel', 'noopener noreferrer nofollow')
    expect(screen.getByText('1 other shop')).toBeInTheDocument()
    expect(screen.getByText(/1 result without a price in EUR left out/)).toBeInTheDocument()
  })

  it('says when my price is the lowest', async () => {
    prices = {
      available: true, suggested: 'x', needs_own_words: false,
      last: { ...FOUND, your_price: 10, cheaper: 0 },
    }
    await open(check(), /Buy/)
    expect(await screen.findByText('Your price is the lowest we found.')).toBeInTheDocument()
  })

  it('waits for my own words when I am in the photo', async () => {
    prices = { available: true, suggested: 'Herren Chino beige', needs_own_words: true, last: null }
    await open(check({ shows_me: true }), /Buy/)
    fireEvent.click(await screen.findByRole('button', { name: 'Find it cheaper online' }))
    expect(screen.getByRole('button', { name: 'Search' })).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Search words'), { target: { value: ' herren  CHINO beige ' } })
    expect(screen.getByRole('button', { name: 'Search' })).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Search words'), { target: { value: 'beige chinos' } })
    expect(screen.getByRole('button', { name: 'Search' })).toBeEnabled()
  })

  it('is there in German', async () => {
    prices = { available: true, suggested: 'x', needs_own_words: false, last: FOUND }
    checks = [check()]
    show('de')
    fireEvent.click(await screen.findByRole('button', { name: /Kaufen/ }))
    expect(await screen.findByText('2 günstiger als dein Preis (60,00 €), ab 19,99 €')).toBeInTheDocument()
  })
})
