'use client';

// FORK: the body profile (spec §6). Photos come as bytes with the login, never as a link.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useSession } from 'next-auth/react';
import { API_BASE_PATH, api, apiErrorFromBody, getAccessToken, networkErrorNow } from '@/lib/api';
import { queryKeys } from '@/lib/hooks/query-keys';
import { useSetTokenIfAvailable } from '@/lib/hooks/use-session-token';

export const SHAPES = ['inverted_triangle', 'trapezoid', 'rectangle', 'triangle', 'oval'] as const;
export const DEPTHS = ['fair', 'light', 'medium', 'tan', 'deep'] as const;
export const UNDERTONES = ['warm', 'cool', 'neutral'] as const;
export const CONTRASTS = ['low', 'medium', 'high'] as const;

export type PhotoKind = 'face' | 'body';

export interface NamedColor {
  name: string;
  hex: string;
}

export interface ProfileValues {
  shape: (typeof SHAPES)[number] | null;
  skin_depth: (typeof DEPTHS)[number] | null;
  undertone: (typeof UNDERTONES)[number] | null;
  contrast: (typeof CONTRASTS)[number] | null;
  best_colors: NamedColor[];
  avoid_colors: NamedColor[];
}

export interface Palette {
  season: string;
  best_colors: NamedColor[];
  avoid_colors: NamedColor[];
}

export interface BodyProfile {
  measurements: Record<string, number | string>;
  ratios: Partial<Record<'chest_waist' | 'shoulder_waist' | 'hip_chest', number>>;
  measured_shape: ProfileValues['shape'];
  values: ProfileValues;
  season: string | null;
  confirmed_at: string | null;
  draft: ProfileValues | null;
  draft_season: string | null;
  status: 'idle' | 'queued' | 'waiting' | 'done' | 'failed';
  error_code: string | null;
  next_try_at: string | null;
  has_face_photo: boolean;
  has_body_photo: boolean;
  advice: { shape: string; advice: string; good: boolean }[];
}

const PATH = '/body-profile';
const POLL_MS = { queued: 4000, waiting: 30000 } as const;

export function useBodyProfile() {
  const { status } = useSession();
  useSetTokenIfAvailable();
  return useQuery({
    queryKey: queryKeys.bodyProfile,
    queryFn: () => api.get<BodyProfile>(PATH),
    enabled: status !== 'loading',
    refetchInterval: ({ state }) => {
      const current = state.data?.status;
      return current === 'queued' || current === 'waiting' ? POLL_MS[current] : false;
    },
  });
}

async function sendPhoto(path: string, init: RequestInit): Promise<Response> {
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

export const loadPhoto = async (kind: PhotoKind) => (await sendPhoto(`/photos/${kind}`, {})).blob();

export const loadPalette = (traits: { undertone: string; contrast: string; skin_depth: string }) =>
  api.get<Palette>(`${PATH}/palette`, { params: traits });

/** Every change answers with the whole profile, which replaces the cached one. */
function useProfileMutation<T>(mutationFn: (input: T) => Promise<BodyProfile>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: T) => {
      // A poll that is under way would otherwise bring the old state back.
      await queryClient.cancelQueries({ queryKey: queryKeys.bodyProfile });
      return mutationFn(input);
    },
    onSuccess: (profile) => queryClient.setQueryData(queryKeys.bodyProfile, profile),
  });
}

export const useSaveMeasurements = () =>
  useProfileMutation((measurements: Record<string, number | string>) =>
    api.put<BodyProfile>(`${PATH}/measurements`, measurements),
  );
export const useConfirmProfile = () =>
  useProfileMutation((values: ProfileValues) => api.put<BodyProfile>(PATH, values));
export const useAnalyseProfile = () =>
  useProfileMutation<void>(() => api.post<BodyProfile>(`${PATH}/analyse`));
export const useDeletePhoto = () =>
  useProfileMutation((kind: PhotoKind) => api.delete<BodyProfile>(`${PATH}/photos/${kind}`));
export const useUploadPhoto = () =>
  useProfileMutation(async ({ kind, file }: { kind: PhotoKind; file: File }) => {
    const body = new FormData();
    body.append('image', file);
    return (await sendPhoto(`/photos/${kind}`, { method: 'POST', body })).json();
  });
