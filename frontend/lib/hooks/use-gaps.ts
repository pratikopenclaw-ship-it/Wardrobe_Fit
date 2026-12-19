'use client';

// FORK: gap report, reuse list, essentials and stores (spec §8 to §10).
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useSession } from 'next-auth/react';
import { api } from '@/lib/api';
import { invalidateItemListCaches } from '@/lib/hooks/cache-invalidation';
import { queryKeys } from '@/lib/hooks/query-keys';
import { useSetTokenIfAvailable } from '@/lib/hooks/use-session-token';
import type { Item } from '@/lib/types';

export const COUNTRIES = ['DE', 'IN'] as const;
export type Country = (typeof COUNTRIES)[number];
export const STORE_CATEGORIES = ['western', 'ethnic', 'footwear'] as const;

export interface ShopLink {
  key: string;
  name: string;
  country: string;
  url: string;
}

export interface Gap {
  key: string;
  source: 'essential' | 'palette';
  kind: 'clothes' | 'shoes' | 'accessory';
  name: string;
  type: string;
  color: string | null;
  color_name: string | null;
  outfits: number | null;
  by_occasion: Record<string, number>;
  avoid_color: boolean;
  links: ShopLink[];
}

export interface GapReport {
  region: string;
  item_count: number;
  has_palette: boolean;
  coverage_min: number;
  occasions: { key: string; name: string; outfits: number; is_low: boolean; has_shoes: boolean }[];
  gaps: Gap[];
}

export interface ReuseCandidate {
  item: Item;
  outfits: number;
  idle_days: number | null;
  avoid_color: boolean;
  rescue: (Pick<Gap, 'key' | 'source' | 'name' | 'color_name'> & { outfits: number })[];
}

export interface ReuseList {
  snooze_days: number;
  candidates: ReuseCandidate[];
  sent: Item[];
}

export interface EssentialFields {
  name: string;
  types: string[];
  subtype: string | null;
  colors: string[];
  pattern: string | null;
  formality: string;
}

export interface StoreFields {
  name: string;
  country: string;
  search_url: string;
  categories: string[];
}

interface Entry {
  key: string;
  position: number;
  is_active: boolean;
}
export type Essential = EssentialFields & Entry;
export type Store = StoreFields & Entry;

function useShoppingQuery<T>(queryKey: readonly string[], path: string) {
  const { status } = useSession();
  useSetTokenIfAvailable();
  return useQuery({
    queryKey,
    queryFn: () => api.get<T>(path),
    enabled: status !== 'loading',
    // Wears, the body profile, occasions and the region all change the report, so opening the
    // page always asks again.
    refetchOnMount: 'always',
  });
}

export const useGapReport = () => useShoppingQuery<GapReport>(queryKeys.shopping.gaps, '/wardrobe-gaps');
export const useReuseList = () => useShoppingQuery<ReuseList>(queryKeys.shopping.reuse, '/reuse');
export const useEssentials = () => useShoppingQuery<Essential[]>(queryKeys.shopping.essentials, '/essentials');
export const useStores = () => useShoppingQuery<Store[]>(queryKeys.shopping.stores, '/stores');

export type ReuseAction = 'keep' | 'send' | 'restore';

export function useReuseAction() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ itemId, action }: { itemId: string; action: ReuseAction }) =>
      api.post<{ item_id: string }>(`/reuse/${itemId}/${action}`),
    // Waits for the new list, so a card does not flash back after its button is free again.
    onSuccess: (_, { itemId }) => {
      invalidateItemListCaches(queryClient);
      queryClient.invalidateQueries({ queryKey: queryKeys.item(itemId) });
      return queryClient.invalidateQueries({ queryKey: queryKeys.shopping.all });
    },
  });
}

/** Adds without a key, edits with one. */
export function useSaveEntry<F>(path: '/essentials' | '/stores') {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ key, edits }: { key?: string; edits: Partial<F> | { is_active: boolean } }) =>
      key ? api.patch(`${path}/${key}`, edits) : api.post(path, edits),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.shopping.all }),
  });
}

export function useDeleteEntry(path: '/essentials' | '/stores') {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (key: string) => api.delete(`${path}/${key}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.shopping.all }),
  });
}
