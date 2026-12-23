// FORK: "See it on me" and My looks (spec §13 phase 6).
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { NextIntlClientProvider } from 'next-intl';
import type { ReactNode } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import constants from '@/messages/en/constants.json';
import errors from '@/messages/en/errors.json';
import laundry from '@/messages/en/laundry.json';
import type { TryOn } from '@/lib/hooks/use-tryon';

vi.unmock('next-intl');
const { api, toast } = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
  toast: { success: vi.fn(), error: vi.fn() },
}));
vi.mock('@/lib/api', async (original) => ({ ...(await original<typeof import('@/lib/api')>()), api }));
vi.mock('sonner', () => ({ toast }));
vi.mock('next-auth/react', () => ({ useSession: () => ({ data: null, status: 'authenticated' }) }));

import LooksPage from '@/app/dashboard/looks/page';
import { SeeItOnMe, SeenOnYouBadge } from '@/components/tryon/see-it-on-me';

const text = laundry.tryon;
const look = (extra: Partial<TryOn> = {}): TryOn => ({
  id: 'r1',
  number: 12,
  status: 'queued',
  error_code: null,
  image_url: null,
  garments: 2,
  estimate_seconds: 400,
  occasion: 'office',
  items: [
    { id: 'a', name: 'Navy shirt', thumbnail_url: null },
    { id: 'b', name: 'Beige chinos', thumbnail_url: null },
  ],
  not_shown: [{ id: 's', name: 'White sneakers', thumbnail_url: null }],
  from_check: false,
  created_at: '2026-12-23T10:00:00Z',
  note: text.note,
  ...extra,
});
const done = (extra: Partial<TryOn> = {}) =>
  look({ status: 'done', image_url: '/api/v1/images/u/tryon-x.jpg?sig=1', ...extra });

interface Answers {
  tryon?: boolean;
  photo?: boolean;
  saved?: TryOn | null;
  started?: TryOn;
  looks?: TryOn[];
}

function answers({ tryon = true, photo = true, saved = null, started = look(), looks = [] }: Answers = {}) {
  api.get.mockImplementation(async (path: string) => {
    if (path === '/health/features') return { tryon, background_removal: false, max_upload_size_mb: 50 };
    if (path === '/body-profile') return { has_body_photo: photo };
    if (path === '/tryon/looks') return looks;
    return started;
  });
  api.post.mockImplementation(async (path: string) => {
    if (path === '/tryon/lookup') return saved;
    if (path === '/outfits/studio') return { id: 'o1' };
    return started;
  });
  api.delete.mockResolvedValue(undefined);
}

function show(node: ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <NextIntlClientProvider locale="en" messages={{ laundry, errors, constants }}>
        {node}
      </NextIntlClientProvider>
    </QueryClientProvider>,
  );
}

const request = { item_ids: ['a', 'b'], occasion: 'office' };

describe('SeeItOnMe', () => {
  beforeEach(() => vi.clearAllMocks());

  it('is hidden while the try-on service is not set up', async () => {
    answers({ tryon: false });
    show(<SeeItOnMe request={request} />);
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.queryByRole('button', { name: text.button })).toBeNull();
  });

  it('asks for a full-length photo when there is none', async () => {
    answers({ photo: false });
    show(<SeeItOnMe request={request} />);
    expect(await screen.findByRole('link', { name: text.addPhoto })).toHaveAttribute('href', '/dashboard/profile');
  });

  it('shows the time it takes, what is left out and the size note', async () => {
    answers();
    show(<SeeItOnMe request={request} />);
    fireEvent.click(await screen.findByRole('button', { name: text.button }));
    expect(await screen.findByText(/about 7 minutes/)).toBeInTheDocument();
    expect(screen.getByText('Not shown: White sneakers')).toBeInTheDocument();
    expect(screen.getByText(text.note)).toBeInTheDocument();
    expect(api.post).toHaveBeenCalledWith('/tryon', request);
  });

  it('shows a saved look by itself, without starting a render', async () => {
    const saved = done();
    answers({ saved });
    show(<SeeItOnMe request={request} />);
    expect(await screen.findByRole('img', { name: 'You wearing look #12' })).toHaveAttribute('src', saved.image_url);
    expect(screen.getByText('Look #12')).toBeInTheDocument();
    expect(screen.getByText(text.note)).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalledWith('/tryon', expect.anything());
  });

  it('hides a saved look and shows it again', async () => {
    answers({ saved: done() });
    show(<SeeItOnMe request={request} />);
    fireEvent.click(await screen.findByRole('button', { name: text.close }));
    fireEvent.click(await screen.findByRole('button', { name: 'Show Look #12' }));
    expect(await screen.findByRole('img', { name: 'You wearing look #12' })).toBeInTheDocument();
  });
});

describe('SeenOnYouBadge', () => {
  beforeEach(() => vi.clearAllMocks());

  it('marks a suggestion that was already seen on you', async () => {
    answers({ saved: done() });
    show(<SeenOnYouBadge itemIds={['a', 'b']} />);
    expect(await screen.findByText('Seen on you · Look #12')).toBeInTheDocument();
  });

  it('says nothing about a look that was never rendered', async () => {
    answers({ saved: null });
    show(<SeenOnYouBadge itemIds={['a', 'b']} />);
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/tryon/lookup', { item_ids: ['a', 'b'] }));
    expect(screen.queryByText(/Seen on you/)).toBeNull();
  });
});

describe('My looks', () => {
  beforeEach(() => vi.clearAllMocks());

  it('lists the looks and wears one today with its shoes', async () => {
    answers({ looks: [done(), done({ id: 'r2', number: 11, from_check: true, occasion: null })] });
    show(<LooksPage />);
    expect(await screen.findByText('Look #12')).toBeInTheDocument();
    expect(screen.getByText('Look #11')).toBeInTheDocument();
    expect(screen.getAllByText(text.note)).toHaveLength(2);
    expect(screen.getByText(text.fromCheck)).toBeInTheDocument();

    const wear = screen.getAllByRole('button', { name: text.wear });
    expect(wear).toHaveLength(1); // the shop check look can't be worn
    fireEvent.click(wear[0]);
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/outfits/studio', {
        items: ['a', 'b', 's'],
        occasion: 'office',
        mark_worn: true,
      }),
    );
  });

  it('deletes a look only after a second tap', async () => {
    answers({ looks: [done()] });
    show(<LooksPage />);
    fireEvent.click(await screen.findByRole('button', { name: text.delete }));
    expect(api.delete).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: text.confirmDelete }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/tryon/r1'));
  });

  it('points to suggestions when there are no looks yet', async () => {
    answers({ looks: [] });
    show(<LooksPage />);
    expect(await screen.findByRole('link', { name: text.toSuggest })).toHaveAttribute('href', '/dashboard/suggest');
  });
});
