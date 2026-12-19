// FORK: the in-store check.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { NextIntlClientProvider } from 'next-intl'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import CheckPage from '@/app/dashboard/check/page'
import { api } from '@/lib/api'
import type { CheckResult, StoreCheck } from '@/lib/hooks/use-store-checks'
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
  status: 'done', error: null, engine: 'cloud',
  tags: { type: 'pants', primary_color: 'beige', pattern: 'solid', formality: null, fit: 'slim' },
  result: RESULT, item_id: null, ...fields,
})

const unread = (fields: Partial<StoreCheck> = {}) =>
  check({
    status: 'needs_tags', engine: null, result: null, error: { code: 'AI_UNREACHABLE', params: {} },
    tags: { type: null, primary_color: null, pattern: null, formality: null, fit: null }, ...fields,
  })

let checks: StoreCheck[]
let sent: { url: string; body: FormData | undefined }[]
let answer: StoreCheck

beforeEach(() => {
  vi.clearAllMocks()
  checks = []
  sent = []
  answer = check()
  vi.mocked(api.get).mockImplementation(async (url: string) =>
    url === '/store-checks' ? checks : emptyApiGet(url))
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
  it('says where the photo goes before it is sent, and sends the switch', async () => {
    answer = check({ status: 'reading', result: null })
    show()
    pick()
    expect(sent).toEqual([])
    expect(screen.getByText(/or the cloud when the Mac is off/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('switch', { name: "I'm in this photo" }))
    expect(screen.getByText(/never goes to the cloud/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Price (optional)'), { target: { value: '59,90' } })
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
    fireEvent.change(screen.getByLabelText('Price (optional)'), { target: { value: 'cheap' } })
    expect(screen.getByRole('button', { name: 'Check it' })).toBeDisabled()
  })
})

describe('the verdict', () => {
  it('shows the reasons, the engine and the numbers', async () => {
    await open(check(), /Buy/)
    expect(screen.getByText('Read by the cloud, judged by the rules')).toBeInTheDocument()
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
    expect(screen.getByText(/No AI answered/)).toBeInTheDocument()
    vi.mocked(api.patch).mockResolvedValue(check({ engine: 'rules' }))
    fireEvent.click(screen.getByRole('button', { name: 'Get the verdict' }))
    expect(await screen.findByText('Described by you, judged by the rules')).toBeInTheDocument()
    expect(api.patch).toHaveBeenCalledWith('/store-checks/c1', {
      tags: { type: 'pants', primary_color: 'beige', pattern: null, formality: null, fit: null },
    })
  })

  it('explains why a private photo was not read, and needs type and colour', async () => {
    await open(unread({ shows_me: true }), /Needs your help/)
    expect(screen.getByText(/this photo goes nowhere else/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Get the verdict' })).toBeDisabled()
  })
})
