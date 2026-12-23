'use client';

// FORK: "See it on me" (spec §13 phase 6). The picture is made on the Mac; this only asks and polls.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useSession } from 'next-auth/react';
import { api } from '@/lib/api';
import { queryKeys } from '@/lib/hooks/query-keys';
import { useSetTokenIfAvailable } from '@/lib/hooks/use-session-token';

export interface LookItem {
  id: string;
  name: string;
  thumbnail_url: string | null;
}

export interface TryOn {
  id: string;
  number: number;
  status: 'queued' | 'waiting' | 'done' | 'failed';
  error_code: string | null;
  image_url: string | null;
  garments: number;
  estimate_seconds: number;
  occasion: string | null;
  items: LookItem[];
  not_shown: LookItem[];
  from_check: boolean;
  created_at: string;
  note: string;
}

export interface TryOnRequest {
  item_ids?: string[];
  store_check_id?: string;
  occasion?: string;
}

const POLL_MS = { queued: 5000, waiting: 30000 } as const;

function pollWhileOpen(data: TryOn | null | undefined): number | false {
  const current = data?.status;
  return current === 'queued' || current === 'waiting' ? POLL_MS[current] : false;
}

/** Same garments in any order are one look, so the key ignores the order. */
function lookKey(itemIds: string[]): string {
  return [...itemIds].sort().join(',');
}

export function useStartTryOn() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: TryOnRequest) => api.post<TryOn>('/tryon', body),
    onSuccess: (answer, body) => {
      if (body.item_ids?.length) qc.setQueryData(queryKeys.tryonLookup(lookKey(body.item_ids)), answer);
      qc.invalidateQueries({ queryKey: queryKeys.tryonLooks });
    },
    // The component shows the error where the button is.
    meta: { toastsOwnErrors: true },
  });
}

export function useTryOn(id: string | null, first?: TryOn) {
  const { status } = useSession();
  useSetTokenIfAvailable();
  return useQuery({
    queryKey: queryKeys.tryon(id ?? 'none'),
    queryFn: () => api.get<TryOn>(`/tryon/${id}`),
    enabled: status !== 'loading' && id !== null,
    initialData: first && first.id === id ? first : undefined,
    refetchInterval: ({ state }) => pollWhileOpen(state.data),
  });
}

/** The saved look for these items, or null. Never starts a render. */
export function useLookup(itemIds: string[], enabled: boolean) {
  const { status } = useSession();
  useSetTokenIfAvailable();
  return useQuery({
    queryKey: queryKeys.tryonLookup(lookKey(itemIds)),
    queryFn: () => api.post<TryOn | null>('/tryon/lookup', { item_ids: itemIds }),
    enabled: enabled && status !== 'loading' && itemIds.length > 0,
    refetchInterval: ({ state }) => pollWhileOpen(state.data),
    meta: { toastsOwnErrors: true },
  });
}

export function useLooks() {
  const { status } = useSession();
  useSetTokenIfAvailable();
  return useQuery({
    queryKey: queryKeys.tryonLooks,
    queryFn: () => api.get<TryOn[]>('/tryon/looks'),
    enabled: status !== 'loading',
  });
}

export function useDeleteLook() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/tryon/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.tryonLooks });
      qc.invalidateQueries({ queryKey: queryKeys.tryonLookupAll });
    },
  });
}
