import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { NextIntlClientProvider } from 'next-intl';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import errors from '@/messages/en/errors.json';
import common from '@/messages/en/common.json';
import constants from '@/messages/en/constants.json';
import laundry from '@/messages/en/laundry.json';
import suggest from '@/messages/en/suggest.json';
import type { Outfit } from '@/lib/types';

vi.unmock('next-intl');
const { api, toast } = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn(), delete: vi.fn(), patch: vi.fn() },
  toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }),
}));
vi.mock('@/lib/api', async (original) => ({ ...(await original<typeof import('@/lib/api')>()), api }));
vi.mock('sonner', () => ({ toast }));
vi.mock('next-auth/react', () => ({ useSession: () => ({ data: null, status: 'authenticated' }) }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock('@/lib/hooks/use-preferences', () => ({
  usePreferences: () => ({ data: { default_occasion: 'office' } }),
}));
vi.mock('@/lib/hooks/use-weather', () => ({ useWeather: () => ({ data: undefined, isLoading: false }) }));
vi.mock('@/lib/hooks/use-items', () => ({ useItem: () => ({ data: undefined }) }));
vi.mock('@/components/shared/occasion-chips', () => ({ OccasionChips: () => null }));
vi.mock('@/components/shared/item-picker', () => ({ ItemPicker: () => null }));

import SuggestPage from '@/app/dashboard/suggest/page';

const outfit = (id: string, shirt: string, extra: Partial<Outfit> = {}) =>
  ({
    id,
    occasion: 'office',
    status: 'pending',
    reasoning: `Outfit ${id}`,
    highlights: [`Why ${id}`],
    engine: 'rules',
    limits: [],
    weather: null,
    items: [
      { id: shirt, type: 'shirt', name: shirt },
      { id: `pants-${id}`, type: 'pants', name: `pants-${id}` },
    ],
    ...extra,
  }) as unknown as Outfit;

async function open(outfits: Outfit[]) {
  api.post.mockImplementation(async (path: string) => (path.endsWith('suggest-options') ? outfits : {}));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <NextIntlClientProvider locale="en" messages={{ errors, common, constants, laundry, suggest }}>
        <SuggestPage />
      </NextIntlClientProvider>
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole('button', { name: suggest.getSuggestion }));
  await screen.findByText(`Outfit ${outfits[0].id}`);
}
const calls = (part: string) => api.post.mock.calls.filter(([path]) => path.includes(part));

beforeEach(() => vi.clearAllMocks());

describe('suggest page with the outfit engine', () => {
  it('logs the wear in one tap and skips the others', async () => {
    await open([outfit('a', 'white'), outfit('b', 'pink')]);
    fireEvent.click(screen.getByRole('button', { name: laundry.engine.wear }));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith(laundry.engine.logged));
    expect(calls('/feedback')).toEqual([['/outfits/a/feedback', { accepted: true, worn: true }]]);
    expect(calls('/skip').map(([path]) => path)).toEqual(['/outfits/b/skip']);
  });

  it('keeps the outfit when the wear could not be saved', async () => {
    await open([outfit('a', 'white')]);
    api.post.mockRejectedValueOnce(new Error('down'));
    fireEvent.click(screen.getByRole('button', { name: laundry.engine.wear }));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(screen.getByText('Outfit a')).toBeInTheDocument();
    expect(calls('/skip')).toEqual([]);
  });

  it('rejects for good, with an undo that brings the outfit back', async () => {
    await open([outfit('a', 'white'), outfit('b', 'pink')]);
    fireEvent.click(screen.getByRole('button', { name: laundry.engine.reject }));
    await screen.findByText('Outfit b');
    expect(screen.queryByText('Outfit a')).toBeNull();

    api.delete.mockResolvedValue(outfit('a', 'white'));
    await act(async () => toast.mock.calls[0][1].action.onClick());
    expect(api.delete).toHaveBeenCalledWith('/outfits/a/rejection');
    expect(screen.getByText('Outfit a')).toBeInTheDocument();
  });

  it('swaps one item and does not offer the earlier ones again', async () => {
    await open([outfit('a', 'white')]);
    for (const next of ['pink', 'navy']) {
      api.post.mockResolvedValueOnce(outfit('a', next));
      const now = next === 'pink' ? 'white' : 'pink';
      fireEvent.click(screen.getByRole('button', { name: `Swap ${now}` }));
      await screen.findByText(next);
    }
    expect(calls('/swap').map(([, body]) => body)).toEqual([
      { item_id: 'white', exclude_items: ['white'] },
      { item_id: 'pink', exclude_items: ['white', 'pink'] },
    ]);
  });

  it('says who ranked the outfits and why there are fewer', async () => {
    await open([outfit('a', 'white', { limits: ['top_repeat', 'made_up'] })]);
    expect(screen.getByText(laundry.engine.by.rules)).toBeInTheDocument();
    expect(screen.getByText(laundry.engine.limits.top_repeat)).toBeInTheDocument();
  });
});
