'use client';

// FORK: "See it on me" (spec §13 phase 6). The picture is made on the Mac; this only asks and polls.
import { useMutation, useQuery } from '@tanstack/react-query';
import { useSession } from 'next-auth/react';
import { api } from '@/lib/api';
import { queryKeys } from '@/lib/hooks/query-keys';
import { useSetTokenIfAvailable } from '@/lib/hooks/use-session-token';

export interface TryOn {
  id: string;
  status: 'queued' | 'waiting' | 'done' | 'failed';
  error_code: string | null;
  image_url: string | null;
  garments: number;
  estimate_seconds: number;
  not_shown: { id: string; name: string }[];
  note: string;
}

export interface TryOnRequest {
  item_ids?: string[];
  store_check_id?: string;
}

const POLL_MS = { queued: 5000, waiting: 30000 } as const;

export function useStartTryOn() {
  return useMutation({
    mutationFn: (body: TryOnRequest) => api.post<TryOn>('/tryon', body),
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
    refetchInterval: ({ state }) => {
      const current = state.data?.status;
      return current === 'queued' || current === 'waiting' ? POLL_MS[current] : false;
    },
  });
}
