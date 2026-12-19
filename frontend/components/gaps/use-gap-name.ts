'use client';

// FORK
import { useTranslations } from 'next-intl';
import type { Gap } from '@/lib/hooks/use-gaps';

const CATEGORIES = ['shirts', 'trousers', 'knitwear', 'kurtas'] as const;

/** An essential has its own name; a palette gap is a colour in a category. */
export function useGapName() {
  const t = useTranslations('laundry.gaps');
  return ({ key, source, name, color_name }: Pick<Gap, 'key' | 'source' | 'name' | 'color_name'>) => {
    if (source === 'essential') return name;
    const category = CATEGORIES.find((value) => key.startsWith(`palette:${value}:`));
    return t('paletteName', {
      color: color_name ?? '',
      category: category ? t(`categories.${category}`) : name,
    });
  };
}
