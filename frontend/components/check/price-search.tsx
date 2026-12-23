'use client';

// FORK: "find it cheaper online" (Phase 4b). Only the words below and the country are sent.
import { useState } from 'react';
import { ExternalLink, Loader2, Search, ShieldCheck } from 'lucide-react';
import { useFormatter, useTranslations } from 'next-intl';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useDescribeError } from '@/lib/errors';
import {
  usePriceSearch,
  useSearchPrices,
  type PriceOffer,
  type PriceSearchView,
  type StoreCheck,
} from '@/lib/hooks/use-store-checks';
import { useMoney } from './price-row';

const sameWords = (a: string, b: string) =>
  a.trim().split(/\s+/).join(' ').toLowerCase() === b.trim().split(/\s+/).join(' ').toLowerCase();

function OfferRow({ offer, money }: { offer: PriceOffer; money: (value: number) => string }) {
  const t = useTranslations('laundry.check.prices');
  return (
    <li>
      <a
        href={offer.link}
        target="_blank"
        rel="noopener noreferrer nofollow"
        className="flex items-center gap-3 p-2 hover:bg-muted"
      >
        <span className="h-14 w-14 shrink-0 overflow-hidden rounded bg-muted">
          {offer.thumbnail && (
            // eslint-disable-next-line @next/next/no-img-element -- a shop's picture, not ours
            <img
              src={offer.thumbnail}
              alt=""
              loading="lazy"
              referrerPolicy="no-referrer"
              className="h-full w-full object-contain"
            />
          )}
        </span>
        <span className="min-w-0 flex-1">
          <span className="line-clamp-2 text-sm">{offer.title}</span>
          <span className="flex items-center gap-1 text-xs text-muted-foreground">
            {offer.trusted && <ShieldCheck aria-hidden="true" className="h-3.5 w-3.5 text-green-600" />}
            {offer.store}
            {offer.trusted && <span className="sr-only">, {t('trusted')}</span>}
          </span>
        </span>
        <span className="shrink-0 text-sm font-semibold">{money(offer.price)}</span>
        <ExternalLink aria-hidden="true" className="h-4 w-4 shrink-0 text-muted-foreground" />
      </a>
    </li>
  );
}

function Results({ found }: { found: PriceSearchView }) {
  const t = useTranslations('laundry.check.prices');
  const format = useFormatter();
  const money = useMoney(found.currency);
  const total = found.trusted.length + found.others.length;

  const summary = () => {
    if (total === 0) return t('nothing');
    if (found.your_price === null) return t('addYourPrice', { cheapest: money(found.cheapest ?? 0) });
    if (!found.cheaper) return t('yoursIsLowest');
    return t('cheaper', {
      count: found.cheaper,
      yours: money(found.your_price),
      cheapest: money(found.cheapest ?? 0),
    });
  };

  return (
    <div className="space-y-3">
      <p className="font-medium" role="status">
        {summary()}
      </p>
      {found.trusted.length > 0 && (
        <div className="space-y-1">
          <h4 className="flex items-center gap-1 text-xs font-medium uppercase text-muted-foreground">
            <ShieldCheck aria-hidden="true" className="h-3.5 w-3.5 text-green-600" />
            {t('trustedShops')}
          </h4>
          <ul className="divide-y rounded-lg border">
            {found.trusted.map((offer, i) => (
              <OfferRow key={`${i}-${offer.link}`} offer={offer} money={money} />
            ))}
          </ul>
        </div>
      )}
      {found.others.length > 0 && (
        <details className="group rounded-lg border">
          <summary className="cursor-pointer p-2 text-sm">
            {t('otherShops', { count: found.others.length })}
          </summary>
          <ul className="divide-y border-t">
            {found.others.map((offer, i) => (
              <OfferRow key={`${i}-${offer.link}`} offer={offer} money={money} />
            ))}
          </ul>
        </details>
      )}
      <p className="text-xs text-muted-foreground">
        {found.dropped > 0 && `${t('dropped', { count: found.dropped, currency: found.currency })} `}
        {t('when', {
          words: found.phrase,
          when: format.dateTime(new Date(found.searched_at), { dateStyle: 'medium', timeStyle: 'short' }),
        })}
        {found.from_cache && ` ${t('fromCache')}`}
      </p>
    </div>
  );
}

export function PriceSearch({ check }: { check: StoreCheck }) {
  const t = useTranslations('laundry.check.prices');
  const describeError = useDescribeError();
  const state = usePriceSearch(check.id);
  const search = useSearchPrices(check.id);
  const [open, setOpen] = useState(false);
  const [phrase, setPhrase] = useState<string | null>(null);

  const data = state.data;
  // No key on the server: no button. Settings says how to add one.
  if (!data?.available) return null;
  const words = phrase ?? data.last?.phrase ?? data.suggested;
  const mustEdit = data.needs_own_words && sameWords(words, data.suggested);
  const blank = words.trim() === '';

  if (!open && !data.last) {
    return (
      <Button variant="outline" className="w-full" onClick={() => setOpen(true)}>
        <Search className="mr-2 h-4 w-4" />
        {t('find')}
      </Button>
    );
  }

  return (
    <section aria-labelledby={`prices-${check.id}`} className="space-y-3 rounded-lg border p-3">
      <h3 id={`prices-${check.id}`} className="font-medium">
        {t('title')}
      </h3>
      <div className="space-y-2">
        <Label htmlFor={`words-${check.id}`}>{t('words')}</Label>
        <div className="flex gap-2">
          <Input
            id={`words-${check.id}`}
            maxLength={120}
            value={words}
            aria-describedby={`words-hint-${check.id}`}
            onChange={(e) => setPhrase(e.target.value)}
          />
          <Button
            disabled={mustEdit || blank || search.isPending}
            aria-label={t('search')}
            onClick={() => search.mutate(words.trim())}
          >
            {search.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
          </Button>
        </div>
        <p id={`words-hint-${check.id}`} className="text-xs text-muted-foreground">
          {data.needs_own_words ? t('ownWords') : t('onlyWords')}
        </p>
      </div>
      {search.isError && (
        <Alert variant="destructive">
          <AlertDescription>{describeError(search.error, t('failed'))}</AlertDescription>
        </Alert>
      )}
      {data.last && <Results found={data.last} />}
    </section>
  );
}
