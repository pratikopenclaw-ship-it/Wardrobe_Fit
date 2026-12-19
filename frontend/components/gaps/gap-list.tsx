'use client';

// FORK: what to buy, with the reason and the shops (spec §8 step 4, §10).
import { useState } from 'react';
import Link from 'next/link';
import { ExternalLink } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { COUNTRIES, type Country, type Gap, type GapReport } from '@/lib/hooks/use-gaps';
import { useOccasionLabel } from '@/lib/hooks/use-translated-constants';
import { CLOTHING_COLORS } from '@/lib/types';
import { useGapName } from './use-gap-name';

const FIRST = 8;
const TOP_OCCASIONS = 3;

function GapCard({ gap, country }: { gap: Gap; country: Country }) {
  const t = useTranslations('laundry.gaps');
  const gapName = useGapName();
  const occasionLabel = useOccasionLabel();
  const name = gapName(gap);
  const links = gap.links.filter((link) => link.country === country);
  const hex = CLOTHING_COLORS.find((color) => color.value === gap.color)?.hex;
  const best = Object.entries(gap.by_occasion)
    .sort(([, a], [, b]) => b - a)
    .slice(0, TOP_OCCASIONS)
    .map(([key, count]) => `${occasionLabel(key)} ${count}`)
    .join(', ');

  return (
    <Card className="space-y-3 p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="flex items-center gap-2 font-medium">
            {hex && (
              <span
                aria-hidden="true"
                className="h-4 w-4 shrink-0 rounded-full border"
                style={{ backgroundColor: hex }}
              />
            )}
            {name}
          </h3>
          <p className="text-sm text-muted-foreground">{t(`reason.${gap.source}`)}</p>
          {gap.avoid_color && (
            <p className="text-sm text-amber-700 dark:text-amber-400">{t('avoidColor')}</p>
          )}
        </div>
        {!!gap.outfits && (
          <span className="shrink-0 rounded-full bg-muted px-2.5 py-1 text-xs font-medium tabular-nums">
            {t(gap.kind === 'shoes' ? 'completes' : 'unlocks', { count: gap.outfits })}
          </span>
        )}
      </div>
      {best && <p className="text-xs text-muted-foreground">{best}</p>}
      {gap.outfits === 0 && (
        <p className="text-xs text-muted-foreground">
          {t(gap.kind === 'shoes' ? 'shoesCovered' : 'unlocksNothing')}
        </p>
      )}
      {links.length > 0 ? (
        <ul aria-label={t('shopsFor', { name })} className="flex flex-wrap gap-2">
          {links.map((link) => (
            <li key={link.key}>
              <a
                href={link.url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs hover:bg-muted"
              >
                {link.name}
                <ExternalLink className="h-3 w-3" aria-hidden="true" />
              </a>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-muted-foreground">{t('noShops')}</p>
      )}
    </Card>
  );
}

export function GapList({ report }: { report: GapReport }) {
  const t = useTranslations('laundry.gaps');
  const home = COUNTRIES.find((value) => value === report.region) ?? 'DE';
  const [picked, setPicked] = useState<Country | null>(null);
  const [all, setAll] = useState(false);
  const country = picked ?? home;
  // The active region comes first.
  const countries = [home, ...COUNTRIES.filter((value) => value !== home)];
  const shown = all ? report.gaps : report.gaps.slice(0, FIRST);

  return (
    <section aria-labelledby="gap-list" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="gap-list" className="text-lg font-semibold">{t('toBuy')}</h2>
        <div role="group" aria-label={t('shops')} className="flex gap-1">
          {countries.map((value) => (
            <Button
              key={value}
              size="sm"
              variant={value === country ? 'default' : 'outline'}
              aria-pressed={value === country}
              onClick={() => setPicked(value)}
            >
              {t(`country.${value}`)}
            </Button>
          ))}
        </div>
      </div>
      {!report.has_palette && (
        <p className="text-sm text-muted-foreground">
          {t.rich('noPalette', {
            link: (text) => (
              <Link href="/dashboard/profile" className="underline underline-offset-4">{text}</Link>
            ),
          })}
        </p>
      )}
      {report.gaps.length === 0 && <p className="py-8 text-center font-medium">{t('nothingMissing')}</p>}
      {shown.map((gap) => <GapCard key={gap.key} gap={gap} country={country} />)}
      {shown.length < report.gaps.length && (
        <Button variant="outline" className="w-full" onClick={() => setAll(true)}>
          {t('showAll', { count: report.gaps.length })}
        </Button>
      )}
    </section>
  );
}
