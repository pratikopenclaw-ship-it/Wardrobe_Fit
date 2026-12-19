'use client';

// FORK: who ranked the outfits, and why there are fewer than three (spec §5).
import { Cpu, Info } from 'lucide-react';
import { useTranslations } from 'next-intl';
import type { Outfit } from '@/lib/types';

const ENGINES = ['local', 'cloud', 'rules'] as const;
const LIMITS = ['top_repeat', 'outfit_repeat', 'rejected', 'shown', 'wardrobe'] as const;

export function EngineNote({ outfit }: { outfit: Outfit }) {
  const t = useTranslations('laundry.engine');
  const engine = ENGINES.find((value) => value === outfit.engine);
  const limits = LIMITS.filter((value) => outfit.limits?.includes(value));
  if (!engine && limits.length === 0) return null;

  return (
    <div className="space-y-2 text-xs text-muted-foreground">
      {limits.length > 0 && (
        <div className="flex gap-2 rounded-lg border p-3" role="note">
          <Info className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <p className="font-medium text-foreground">{t('fewer')}</p>
            {limits.map((limit) => (
              <p key={limit}>{t(`limits.${limit}`)}</p>
            ))}
          </div>
        </div>
      )}
      {engine && (
        <p className="flex items-center justify-center gap-1.5">
          <Cpu className="h-3.5 w-3.5" />
          {t(`by.${engine}`)}
        </p>
      )}
    </div>
  );
}
