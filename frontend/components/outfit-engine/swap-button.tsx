'use client';

// FORK: trade one item of a suggested outfit for the next best fit (spec §5).
import { useRef, useState } from 'react';
import { Loader2, Repeat2 } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { api } from '@/lib/api';
import { useDescribeError } from '@/lib/errors';
import type { Outfit } from '@/lib/types';

/** Items already seen per outfit, so that each tap moves on to another one. */
export function useSwapItem(onSwapped: (outfit: Outfit) => void) {
  const t = useTranslations('laundry.engine');
  const describeError = useDescribeError();
  const tried = useRef(new Map<string, Set<string>>());
  const [swappingId, setSwappingId] = useState<string | null>(null);

  const swap = async (outfit: Outfit, itemId: string) => {
    const seen = tried.current.get(outfit.id) ?? new Set<string>();
    tried.current.set(outfit.id, seen.add(itemId));
    setSwappingId(itemId);
    try {
      onSwapped(
        await api.post<Outfit>(`/outfits/${outfit.id}/swap`, {
          item_id: itemId,
          exclude_items: Array.from(seen),
        }),
      );
    } catch (error) {
      // Start over, so that the next tap offers the earlier ones again.
      tried.current.delete(outfit.id);
      toast.error(describeError(error, t('swapError')));
    } finally {
      setSwappingId(null);
    }
  };
  return { swap, swappingId };
}

export function SwapButton({ name, busy, disabled, onClick }: {
  name: string;
  busy: boolean;
  disabled: boolean;
  onClick: () => void;
}) {
  const t = useTranslations('laundry.engine');
  return (
    <Button
      type="button"
      variant="secondary"
      size="icon"
      className="absolute right-1.5 top-1.5 z-10 h-9 w-9 rounded-full shadow-sm"
      aria-label={t('swap', { name })}
      title={t('swap', { name })}
      disabled={disabled}
      onClick={onClick}
    >
      {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Repeat2 className="h-4 w-4" />}
    </Button>
  );
}
