'use client';

// FORK: laundry basket, occasions, wash rules and region.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useSession } from 'next-auth/react';
import { api } from '@/lib/api';
import { invalidateEveryItemWearCache } from '@/lib/hooks/cache-invalidation';
import { queryKeys } from '@/lib/hooks/query-keys';
import { useSetTokenIfAvailable } from '@/lib/hooks/use-session-token';
import type { Item } from '@/lib/types';

export interface Laundry {
  laundry: Item[];
  dry_clean: Item[];
}

export interface OccasionRule {
  key: string;
  name: string;
  parent: string | null;
  formality_min: number;
  formality_max: number;
  allowed_categories: string[];
  preferred_categories: string[];
  excluded_types: string[];
  preferred_color_families: string[];
  avoid_color_families: string[];
  notes: string | null;
  position: number;
  is_active: boolean;
  top_repeat_days: number;
}

export type OccasionRuleEdits = Partial<Omit<OccasionRule, 'key' | 'name' | 'parent' | 'position'>>;

export interface WashRule {
  id: number;
  category: string | null;
  type: string | null;
  subtype: string | null;
  wear_limit: number;
  care: string;
}

export interface WardrobeSettings {
  region: string;
  climates: { key: string; region: string; multiplier: number }[];
}

function useRuleQuery<T>(queryKey: readonly string[], path: string) {
  const { status } = useSession();
  useSetTokenIfAvailable();
  return useQuery({ queryKey, queryFn: () => api.get<T>(path), enabled: status !== 'loading' });
}

export const useLaundry = () => useRuleQuery<Laundry>(queryKeys.laundry, '/laundry');
export const useOccasionRules = () => useRuleQuery<OccasionRule[]>(queryKeys.occasionRules, '/occasions');
export const useWashRules = () => useRuleQuery<WashRule[]>(queryKeys.washRules, '/wash-rules');
export const useWardrobeSettings = () =>
  useRuleQuery<WardrobeSettings>(queryKeys.wardrobeSettings, '/wardrobe-settings');

export function useWashItems() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (itemIds: string[]) =>
      api.post<{ updated: number }>('/laundry/wash', { item_ids: itemIds }),
    onSuccess: (_, itemIds) => {
      invalidateEveryItemWearCache(queryClient);
      for (const id of itemIds) queryClient.invalidateQueries({ queryKey: queryKeys.washHistory(id) });
    },
  });
}

export function useSendToLaundry() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ itemIds, sent }: { itemIds: string[]; sent: boolean }) =>
      api.post<{ updated: number }>('/laundry/send', { item_ids: itemIds, sent }),
    onSuccess: () => invalidateEveryItemWearCache(queryClient),
  });
}

export function useUpdateOccasionRule() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ key, edits }: { key: string; edits: OccasionRuleEdits }) =>
      api.patch<OccasionRule>(`/occasions/${key}`, edits),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.occasionRules }),
  });
}

export function useUpdateWashRule() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, edits }: { id: number; edits: { wear_limit?: number; care?: string } }) =>
      api.patch<WashRule>(`/wash-rules/${id}`, edits),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.washRules });
      invalidateEveryItemWearCache(queryClient);
    },
  });
}

export function useUpdateWardrobeSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (edits: { region?: string; multiplier?: number }) =>
      api.patch<WardrobeSettings>('/wardrobe-settings', edits),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.wardrobeSettings, data);
      invalidateEveryItemWearCache(queryClient);
    },
  });
}
