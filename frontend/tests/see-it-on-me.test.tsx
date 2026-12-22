// FORK: "See it on me" (spec §13 phase 6).
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { NextIntlClientProvider } from 'next-intl';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import errors from '@/messages/en/errors.json';
import laundry from '@/messages/en/laundry.json';
import type { TryOn } from '@/lib/hooks/use-tryon';

vi.unmock('next-intl');
const { api } = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
}));
vi.mock('@/lib/api', async (original) => ({ ...(await original<typeof import('@/lib/api')>()), api }));
vi.mock('next-auth/react', () => ({ useSession: () => ({ data: null, status: 'authenticated' }) }));

import { SeeItOnMe } from '@/components/tryon/see-it-on-me';

const text = laundry.tryon;
const render_ = (extra: Partial<TryOn> = {}): TryOn => ({
  id: 'r1',
  status: 'queued',
  error_code: null,
  image_url: null,
  garments: 2,
  estimate_seconds: 400,
  not_shown: [{ id: 's', name: 'White sneakers' }],
  note: text.note,
  ...extra,
});

function answers({ tryon = true, photo = true, first = render_(), later = render_() } = {}) {
  api.get.mockImplementation(async (path: string) => {
    if (path === '/health/features') return { tryon, background_removal: false, max_upload_size_mb: 50 };
    if (path === '/body-profile') return { has_body_photo: photo };
    return later;
  });
  api.post.mockResolvedValue(first);
}

function show() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <NextIntlClientProvider locale="en" messages={{ laundry, errors }}>
        <SeeItOnMe request={{ item_ids: ['a', 'b'] }} />
      </NextIntlClientProvider>
    </QueryClientProvider>,
  );
}

describe('SeeItOnMe', () => {
  beforeEach(() => vi.clearAllMocks());

  it('is hidden while the try-on service is not set up', async () => {
    answers({ tryon: false });
    show();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.queryByRole('button', { name: text.button })).toBeNull();
  });

  it('asks for a full-length photo when there is none', async () => {
    answers({ photo: false });
    show();
    expect(await screen.findByRole('link', { name: text.addPhoto })).toHaveAttribute('href', '/dashboard/profile');
  });

  it('shows the time it takes, what is left out and the size note', async () => {
    answers();
    show();
    fireEvent.click(await screen.findByRole('button', { name: text.button }));
    expect(await screen.findByText(/about 7 minutes/)).toBeInTheDocument();
    expect(screen.getByText('Not shown: White sneakers')).toBeInTheDocument();
    expect(screen.getByText(text.note)).toBeInTheDocument();
    expect(api.post).toHaveBeenCalledWith('/tryon', { item_ids: ['a', 'b'] });
  });

  it('shows the picture when it is ready', async () => {
    const done = render_({ status: 'done', image_url: '/api/v1/images/u/tryon-x.jpg?sig=1' });
    answers({ first: done, later: done });
    show();
    fireEvent.click(await screen.findByRole('button', { name: text.button }));
    expect(await screen.findByRole('img', { name: text.alt })).toHaveAttribute('src', done.image_url);
    expect(screen.getByText(text.note)).toBeInTheDocument();
  });
});
