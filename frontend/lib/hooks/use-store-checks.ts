'use client';

// FORK: the in-store check (spec §11). Photos come as bytes with the login, never as a link.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useSession } from 'next-auth/react';
import { API_BASE_PATH, api, apiErrorFromBody, getAccessToken, networkErrorNow } from '@/lib/api';
import { invalidateItemListCaches } from '@/lib/hooks/cache-invalidation';
import { queryKeys } from '@/lib/hooks/query-keys';
import { useSetTokenIfAvailable } from '@/lib/hooks/use-session-token';
import type { Gap } from '@/lib/hooks/use-gaps';
import type { Item } from '@/lib/types';

export interface CheckTags {
  type: string | null;
  primary_color: string | null;
  pattern: string | null;
  formality: string | null;
  fit: string | null;
}

export interface CheckResult {
  verdict: 'buy' | 'maybe' | 'skip';
  reasons: { code: string; good: boolean | null; count: number | null; text: string | null }[];
  duplicates: Item[];
  outfits: number | null;
  by_occasion: Record<string, number>;
  palette: 'best' | 'avoid' | 'neutral' | 'other' | null;
  fit: { advice: string; good: boolean }[];
  gaps: Pick<Gap, 'key' | 'source' | 'name' | 'color_name'>[];
  wears_per_year: number | null;
  cost_per_wear: number | null;
}

export interface StoreCheck {
  id: string;
  created_at: string;
  shows_me: boolean;
  price: number | null;
  currency: string;
  size: string | null;
  status: 'reading' | 'needs_tags' | 'done';
  error: { code: string; params: Record<string, string | number> } | null;
  engine: 'local' | 'rules' | null;
  tags: CheckTags;
  result: CheckResult | null;
  item_id: string | null;
  outcome: Outcome;
  outcome_reason: NotBoughtReason | null;
  outcome_note: string | null;
}

export type Outcome = 'open' | 'bought' | 'not_bought';
export const NOT_BOUGHT_REASONS = ['too_expensive', 'didnt_fit', 'dont_need', 'found_cheaper', 'other'] as const;
export type NotBoughtReason = (typeof NOT_BOUGHT_REASONS)[number];

export interface PriceOffer {
  title: string;
  store: string;
  price: number;
  currency: string;
  link: string;
  thumbnail: string | null;
  trusted: boolean;
}

export interface PriceSearchView {
  phrase: string;
  country: string;
  currency: string;
  searched_at: string;
  from_cache: boolean;
  trusted: PriceOffer[];
  others: PriceOffer[];
  dropped: number;
  your_price: number | null;
  cheaper: number | null;
  cheapest: number | null;
}

export interface PriceSearchState {
  available: boolean;
  suggested: string;
  needs_own_words: boolean;
  last: PriceSearchView | null;
}

export interface PriceSearchUsage {
  available: boolean;
  used: number;
  limit: number;
  month: string;
}

export interface NewCheck {
  photo: Blob;
  showsMe: boolean;
  price: string;
  size: string;
}

const PATH = '/store-checks';
const POLL_MS = 1500;
const MAX_PX = 1600;

/** Shop networks are slow, and the server keeps no more pixels than this. */
export async function shrinkPhoto(file: File): Promise<Blob> {
  try {
    const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' });
    const scale = Math.min(1, MAX_PX / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext('2d')!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    const small = await new Promise<Blob | null>((done) => canvas.toBlob(done, 'image/jpeg', 0.9));
    return small ?? file;
  } catch {
    // The server can read more formats than some browsers.
    return file;
  }
}

async function send(path: string, init: RequestInit): Promise<Response> {
  const token = getAccessToken();
  let response: Response;
  try {
    response = await fetch(`${API_BASE_PATH}${PATH}${path}`, {
      ...init,
      cache: 'no-store',
      credentials: 'include',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
  } catch {
    throw networkErrorNow();
  }
  if (!response.ok) throw apiErrorFromBody(response.status, await response.json().catch(() => ({})));
  return response;
}

const photoName = (photo: Blob) =>
  photo instanceof File ? photo.name : 'photo.jpg';

export const loadCheckPhoto = async (id: string) => (await send(`/${id}/photo`, {})).blob();

export function useStoreChecks() {
  const { status } = useSession();
  useSetTokenIfAvailable();
  return useQuery({
    queryKey: queryKeys.storeChecks,
    queryFn: () => api.get<StoreCheck[]>(PATH),
    enabled: status !== 'loading',
    refetchInterval: ({ state }) =>
      state.data?.some((check) => check.status === 'reading') ? POLL_MS : false,
  });
}

/** Only open, bought or not bought checks, for the history filter. */
export function useStoreChecksWith(outcome: Outcome | null) {
  const { status } = useSession();
  useSetTokenIfAvailable();
  return useQuery({
    queryKey: queryKeys.storeChecksWith(outcome ?? 'all'),
    queryFn: () => api.get<StoreCheck[]>(PATH, outcome ? { params: { outcome } } : undefined),
    enabled: status !== 'loading' && outcome !== null,
  });
}

/** Every change answers with the whole check, which replaces the cached one. */
function useCheckMutation<T>(mutationFn: (input: T) => Promise<StoreCheck>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: T) => {
      // A poll that is under way would otherwise bring the old state back.
      await queryClient.cancelQueries({ queryKey: queryKeys.storeChecks });
      return mutationFn(input);
    },
    onSuccess: (check) => {
      queryClient.setQueryData<StoreCheck[]>(queryKeys.storeChecks, (checks = []) =>
        checks.some(({ id }) => id === check.id)
          ? checks.map((old) => (old.id === check.id ? check : old))
          : [check, ...checks],
      );
      if (check.item_id) invalidateItemListCaches(queryClient);
      // The filtered lists may no longer hold it, or now hold it.
      queryClient.invalidateQueries({ queryKey: queryKeys.storeChecksFiltered });
      // A new price changes the comparison with the offers found.
      queryClient.invalidateQueries({ queryKey: queryKeys.priceSearch(check.id) });
    },
    // The poll was stopped, so a failed change has to start it again.
    onError: () => queryClient.invalidateQueries({ queryKey: queryKeys.storeChecks }),
  });
}

export const useCreateCheck = () =>
  useCheckMutation(async ({ photo, showsMe, price, size }: NewCheck) => {
    const body = new FormData();
    body.append('image', photo, photoName(photo));
    body.append('shows_me', String(showsMe));
    if (price) body.append('price', price);
    if (size) body.append('size', size);
    return (await send('', { method: 'POST', body })).json();
  });

export const useUpdateCheck = () =>
  useCheckMutation(
    ({ id, ...edits }: { id: string; tags?: CheckTags; price?: string | null; size?: string | null }) =>
      api.patch<StoreCheck>(`${PATH}/${id}`, edits),
  );

export const useReadAgain = () =>
  useCheckMutation((id: string) => api.post<StoreCheck>(`${PATH}/${id}/read`));

export const useBuyCheck = () =>
  useCheckMutation(async ({ id, photo }: { id: string; photo?: Blob }) => {
    const body = new FormData();
    if (photo) body.append('image', photo, photoName(photo));
    return (await send(`/${id}/buy`, { method: 'POST', body: photo ? body : undefined })).json();
  });

export function useDeleteCheck() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      await queryClient.cancelQueries({ queryKey: queryKeys.storeChecks });
      return api.delete(`${PATH}/${id}`);
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: queryKeys.storeChecks }),
  });
}

export const useSetOutcome = () =>
  useCheckMutation(
    ({ id, ...body }: { id: string; outcome: 'open' | 'not_bought'; reason?: NotBoughtReason; note?: string }) =>
      api.post<StoreCheck>(`${PATH}/${id}/outcome`, body),
  );

const priceSearchKey = queryKeys.priceSearch;
const priceSearchUsageKey = queryKeys.priceSearchUsage;

/** The suggested words and the last offers found. */
export function usePriceSearch(id: string, enabled = true) {
  const { status } = useSession();
  useSetTokenIfAvailable();
  return useQuery({
    queryKey: priceSearchKey(id),
    queryFn: () => api.get<PriceSearchState>(`${PATH}/${id}/price-search`),
    enabled: status !== 'loading' && enabled,
  });
}

export function useSearchPrices(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (phrase: string) => api.post<PriceSearchView>(`${PATH}/${id}/price-search`, { phrase }),
    onSuccess: (last) => {
      queryClient.setQueryData<PriceSearchState>(priceSearchKey(id), (state) => state && { ...state, last });
      queryClient.invalidateQueries({ queryKey: priceSearchUsageKey });
    },
  });
}

/** Whether the search is set up, and this month's searches. */
export function usePriceSearchUsage() {
  const { status } = useSession();
  useSetTokenIfAvailable();
  return useQuery({
    queryKey: priceSearchUsageKey,
    queryFn: () => api.get<PriceSearchUsage>(`${PATH}/price-search`),
    enabled: status !== 'loading',
  });
}
