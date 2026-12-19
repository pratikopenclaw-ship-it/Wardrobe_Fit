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
  engine: 'local' | 'cloud' | 'rules' | null;
  tags: CheckTags;
  result: CheckResult | null;
  item_id: string | null;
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
