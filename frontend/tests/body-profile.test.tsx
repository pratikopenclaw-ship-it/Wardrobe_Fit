import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { NextIntlClientProvider } from 'next-intl';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import errors from '@/messages/en/errors.json';
import laundry from '@/messages/en/laundry.json';
import type { BodyProfile } from '@/lib/hooks/use-body-profile';

vi.unmock('next-intl');
const { api, toast } = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
  toast: { success: vi.fn(), error: vi.fn() },
}));
vi.mock('@/lib/api', async (original) => ({ ...(await original<typeof import('@/lib/api')>()), api }));
vi.mock('sonner', () => ({ toast }));
vi.mock('next-auth/react', () => ({ useSession: () => ({ data: null, status: 'authenticated' }) }));

import BodyProfilePage from '@/app/dashboard/profile/page';

const text = laundry.profile;
const empty = { shape: null, skin_depth: null, undertone: null, contrast: null, best_colors: [], avoid_colors: [] };
const draft = {
  ...empty,
  shape: 'rectangle' as const,
  best_colors: [{ name: 'Olive', hex: '#6b6b2f' }],
};
const profile = (extra: Partial<BodyProfile> = {}): BodyProfile => ({
  measurements: { chest: 100 },
  ratios: {},
  measured_shape: null,
  values: empty,
  season: null,
  confirmed_at: null,
  draft: null,
  draft_season: null,
  status: 'idle',
  error_code: null,
  next_try_at: null,
  has_face_photo: false,
  has_body_photo: false,
  advice: [
    { shape: 'rectangle', advice: 'Layers help.', good: true },
    { shape: 'oval', advice: 'Open jackets help.', good: true },
  ],
  ...extra,
});

async function open(data: BodyProfile) {
  api.get.mockResolvedValue(data);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <NextIntlClientProvider locale="en" messages={{ errors, laundry }}>
        <BodyProfilePage />
      </NextIntlClientProvider>
    </QueryClientProvider>,
  );
  await screen.findByText(text.measurements);
}
const click = (name: string) => fireEvent.click(screen.getByRole('button', { name }));

beforeEach(() => vi.clearAllMocks());

describe('body profile page', () => {
  it('saves measurements as numbers, with a comma too, and refuses text', async () => {
    await open(profile());
    api.put.mockResolvedValue(profile());
    const waist = screen.getByLabelText(text.fields.waist);
    fireEvent.change(waist, { target: { value: 'wide' } });
    click(text.saveMeasurements);
    expect(toast.error).toHaveBeenCalledWith('Waist must be a number above 0.');
    expect(api.put).not.toHaveBeenCalled();

    fireEvent.change(waist, { target: { value: '85,5' } });
    click(text.saveMeasurements);
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    expect(api.put).toHaveBeenCalledWith('/body-profile/measurements', { chest: 100, waist: 85.5 });
  });

  it('shows a draft as a suggestion and uses it only on request', async () => {
    await open(profile({ draft, status: 'done' }));
    expect(screen.getByText(text.draft)).toBeInTheDocument();
    expect(screen.getByText('Layers help.')).toBeInTheDocument();
    expect(screen.queryByText('Open jackets help.')).toBeNull();
    expect(api.put).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(text.colors.name), { target: { value: 'Moss' } });
    api.put.mockResolvedValue(profile({ values: draft, confirmed_at: '2026-12-19T10:00:00Z' }));
    click(text.use);
    await screen.findByText(text.inUse);
    expect(api.put).toHaveBeenCalledWith('/body-profile', {
      ...draft,
      best_colors: [{ name: 'Moss', hex: '#6b6b2f' }],
    });
  });

  it('says that it waits for the Mac, or why the analysis failed', async () => {
    await open(profile());
    api.post.mockResolvedValueOnce(profile({ status: 'waiting' }));
    click(text.analysis.start);
    await screen.findByText(text.analysis.waiting);
    api.post.mockResolvedValueOnce(profile({ status: 'failed', error_code: 'AI_LOCAL_ONLY' }));
    click(text.analysis.start);
    await screen.findByText(errors.AI_LOCAL_ONLY);
  });
});
