'use client';

// FORK: what the item card shows about washing and review (spec §7).
import { Droplets } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { cn } from '@/lib/utils';
import type { Item } from '@/lib/types';

export function WashBadge({ item }: { item: Item }) {
  const t = useTranslations('laundry.badge');
  const inBasket = item.wardrobe_status === 'laundry' || item.wardrobe_status === 'dry_clean';
  if (!inBasket && item.wears_left == null) return null;
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium',
        inBasket ? 'bg-amber-500/90 text-white' : 'bg-background/80 text-foreground backdrop-blur-sm',
      )}
    >
      {inBasket && <Droplets className="h-3 w-3" aria-hidden="true" />}
      {item.wardrobe_status === 'dry_clean'
        ? t('dryClean')
        : inBasket
          ? t('laundry')
          : t('wearsLeft', { count: item.wears_left ?? 0 })}
    </span>
  );
}

export function ReviewBadge({ item }: { item: Item }) {
  const t = useTranslations('laundry.badge');
  if (!item.needs_review || item.status !== 'ready') return null;
  return (
    <span className="inline-flex rounded-full bg-blue-600/90 px-2 py-0.5 text-[10px] font-medium text-white">
      {t('needsReview')}
    </span>
  );
}
