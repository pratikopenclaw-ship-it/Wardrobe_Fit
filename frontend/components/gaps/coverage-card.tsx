'use client';

// FORK: outfits per occasion (spec §8 step 1).
import { useTranslations } from 'next-intl';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import type { GapReport } from '@/lib/hooks/use-gaps';
import { useOccasionLabel } from '@/lib/hooks/use-translated-constants';
import { cn } from '@/lib/utils';

export function CoverageCard({ report }: { report: GapReport }) {
  const t = useTranslations('laundry.gaps');
  const occasionLabel = useOccasionLabel();
  const shoeless = report.occasions.filter((o) => o.outfits > 0 && !o.has_shoes);
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('coverage')}</CardTitle>
        <CardDescription>{t('coverageHint', { min: report.coverage_min })}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          {report.occasions.map((occasion) => (
            <li
              key={occasion.key}
              className={cn('rounded-md border p-3', occasion.is_low && 'border-amber-500/60')}
            >
              <span className="block truncate text-sm">{occasionLabel(occasion.key)}</span>
              <span className="text-xl font-semibold tabular-nums">{occasion.outfits}</span>
              {occasion.is_low && (
                <span className="ml-2 text-xs text-amber-700 dark:text-amber-400">{t('low')}</span>
              )}
            </li>
          ))}
        </ul>
        {shoeless.length > 0 && (
          <p className="text-sm text-muted-foreground">
            {t('noShoes', { occasions: shoeless.map((o) => occasionLabel(o.key)).join(', ') })}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
