'use client';

// FORK: one check, from reading the photo to the verdict and the purchase.
import { useState } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import { Camera, Check, Loader2, Minus, Pencil, RotateCcw, ShoppingBag, X } from 'lucide-react';
import { useLocale, useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { useGapName } from '@/components/gaps/use-gap-name';
import { Alert, AlertDescription } from '@/components/ui/alert';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { translateCode, useDescribeError, type ErrorTranslator } from '@/lib/errors';
import {
  shrinkPhoto,
  useBuyCheck,
  useDeleteCheck,
  useReadAgain,
  type CheckResult,
  type StoreCheck,
} from '@/lib/hooks/use-store-checks';
import { useColorLabel, useOccasionLabel, useTypeLabel } from '@/lib/hooks/use-translated-constants';
import { SeeItOnMe } from '@/components/tryon/see-it-on-me';
import { cn } from '@/lib/utils';
import { CheckPhoto } from './check-photo';
import { Outcome } from './outcome';
import { PriceRow } from './price-row';
import { PriceSearch } from './price-search';
import { PhotoButton } from './photo-button';
import { TagsForm } from './tags-form';

const VERDICT_STYLE = {
  buy: 'bg-green-600 text-white',
  maybe: 'bg-amber-500 text-black',
  skip: 'bg-red-600 text-white',
} as const;

export function VerdictBadge({ verdict, large }: { verdict: CheckResult['verdict']; large?: boolean }) {
  const t = useTranslations('laundry.check');
  return (
    <span
      className={cn(
        'inline-block rounded-full font-semibold',
        large ? 'px-5 py-1.5 text-xl' : 'px-2.5 py-0.5 text-xs',
        VERDICT_STYLE[verdict],
      )}
    >
      {t(`verdict.${verdict}`)}
    </span>
  );
}

/** `Beige trousers`, as far as it is known. */
export function useCheckName() {
  const t = useTranslations('laundry.check');
  const typeLabel = useTypeLabel();
  const colorLabel = useColorLabel();
  return ({ tags: { type, primary_color } }: StoreCheck) => {
    if (!type || type === 'unknown') return t('unknownItem');
    return primary_color
      ? t('itemName', { type: typeLabel(type), color: colorLabel(primary_color) })
      : typeLabel(type);
  };
}

function Reasons({ result }: { result: CheckResult }) {
  const t = useTranslations('laundry.check');
  return (
    <ul className="space-y-2">
      {result.reasons.map(({ code, good, count, text }) => {
        const Icon = good === null ? Minus : good ? Check : X;
        return (
          <li key={code} className="flex gap-2 text-sm">
            <Icon
              aria-hidden="true"
              className={cn(
                'mt-0.5 h-4 w-4 shrink-0',
                good === null ? 'text-muted-foreground' : good ? 'text-green-600' : 'text-red-600',
              )}
            />
            {good !== null && <span className="sr-only">{t(good ? 'for' : 'against')}</span>}
            {/* Fit advice comes from the rule table and has no translation. */}
            <span>{text ?? t(`reasons.${code}`, { count: count ?? 0 })}</span>
          </li>
        );
      })}
    </ul>
  );
}

function Details({ check, result }: { check: StoreCheck; result: CheckResult }) {
  const t = useTranslations('laundry.check');
  const locale = useLocale();
  const occasionLabel = useOccasionLabel();
  const typeLabel = useTypeLabel();
  const gapName = useGapName();
  const money = (value: number) =>
    new Intl.NumberFormat(locale, { style: 'currency', currency: check.currency }).format(value);
  const occasions = Object.entries(result.by_occasion).sort(([, a], [, b]) => b - a);

  return (
    <div className="space-y-4 text-sm">
      {result.duplicates.length > 0 && (
        <div className="space-y-2">
          <h3 className="font-medium">{t('youOwn')}</h3>
          <ul className="flex gap-2 overflow-x-auto">
            {result.duplicates.map((item) => (
              <li key={item.id}>
                <Link
                  href={`/dashboard/wardrobe?item=${item.id}`}
                  aria-label={item.name || typeLabel(item.type)}
                  className="relative block h-20 w-20 overflow-hidden rounded bg-muted"
                >
                  {item.thumbnail_url && (
                    <Image src={item.thumbnail_url} alt="" fill className="object-contain" sizes="80px" />
                  )}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
      <dl className="space-y-2 [&_dt]:text-muted-foreground">
        {occasions.length > 0 && (
          <div>
            <dt>{t('newOutfits')}</dt>
            <dd>{occasions.map(([key, count]) => `${occasionLabel(key)} ${count}`).join(', ')}</dd>
          </div>
        )}
        {result.gaps.length > 0 && (
          <div>
            <dt>{t('fills')}</dt>
            <dd>{result.gaps.map(gapName).join(', ')}</dd>
          </div>
        )}
        {result.cost_per_wear !== null && result.wears_per_year !== null && (
          <div>
            <dt>{t('costPerWear')}</dt>
            <dd>{t('cost', { cost: money(result.cost_per_wear), price: money(check.price ?? 0), count: result.wears_per_year })}</dd>
          </div>
        )}
        {result.fit.length > 0 && (
          <div>
            <dt>{t('fit')}</dt>
            <dd>{result.fit.map(({ advice }) => advice).join(' ')}</dd>
          </div>
        )}
      </dl>
    </div>
  );
}

function Buy({ check }: { check: StoreCheck }) {
  const t = useTranslations('laundry.check');
  const describeError = useDescribeError();
  const buy = useBuyCheck();
  const run = async (file?: File) => {
    try {
      await buy.mutateAsync({ id: check.id, photo: file && (await shrinkPhoto(file)) });
      toast.success(t('added'));
    } catch (error) {
      toast.error(describeError(error, t('error')));
    }
  };

  if (check.item_id) {
    return (
      <Button asChild variant="outline" className="w-full">
        <Link href={`/dashboard/wardrobe?item=${check.item_id}`}>{t('inWardrobe')}</Link>
      </Button>
    );
  }
  const icon = (Icon: typeof Camera) =>
    buy.isPending ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Icon className="mr-2 h-4 w-4" />;
  if (check.shows_me) {
    return (
      <div className="space-y-2">
        <PhotoButton
          camera
          className="w-full"
          label={t('boughtWithPhoto')}
          icon={icon(Camera)}
          disabled={buy.isPending}
          onPick={run}
        />
        <p className="text-xs text-muted-foreground">{t('boughtWithPhotoHint')}</p>
      </div>
    );
  }
  return (
    <Button className="w-full" disabled={buy.isPending} onClick={() => run()}>
      {icon(ShoppingBag)}
      {t('bought')}
    </Button>
  );
}

export function CheckCard({ check, onDeleted }: { check: StoreCheck; onDeleted: () => void }) {
  const t = useTranslations('laundry.check');
  const te = useTranslations('errors') as unknown as ErrorTranslator;
  const describeError = useDescribeError();
  const nameOf = useCheckName();
  const readAgain = useReadAgain();
  const remove = useDeleteCheck();
  const [editing, setEditing] = useState(false);
  const { status, result, error } = check;
  const onError = (e: unknown) => toast.error(describeError(e, t('error')));
  const name = nameOf(check);

  const why = () => {
    if (error?.code === 'AI_UNREACHABLE') return t('noAi');
    return translateCode(error?.code, error?.params, te) ?? t('unreadable');
  };

  return (
    <Card className="space-y-4 p-4">
      <div className="flex gap-4">
        <CheckPhoto id={check.id} alt={name} className="h-32 w-24" />
        <div className="min-w-0 flex-1 space-y-2" role="status">
          {status === 'reading' && (
            <p className="flex items-center gap-2 text-sm">
              <Loader2 className="h-4 w-4 shrink-0 animate-spin" />
              {t('reading')}
            </p>
          )}
          {status === 'needs_tags' && <p className="font-medium">{t('whatIsIt')}</p>}
          {result && (
            <>
              <VerdictBadge verdict={result.verdict} large />
              <h2 className="font-medium">{name}</h2>
              {check.engine && <p className="text-xs text-muted-foreground">{t(`engine.${check.engine}`)}</p>}
            </>
          )}
        </div>
        {/* Cancel: the check and its photo are gone for good. A bought item stays. */}
        <AlertDialog>
          <AlertDialogTrigger asChild>
            <Button variant="ghost" size="icon" aria-label={t('cancel')} disabled={remove.isPending}>
              <X className="h-4 w-4" />
            </Button>
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>{t('cancelTitle')}</AlertDialogTitle>
              <AlertDialogDescription>
                {t(check.item_id ? 'cancelBoughtText' : 'cancelText')}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>{t('keep')}</AlertDialogCancel>
              <AlertDialogAction onClick={() => remove.mutate(check.id, { onSuccess: onDeleted, onError })}>
                {t('cancelConfirm')}
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </div>

      {status === 'needs_tags' && (
        <>
          <Alert>
            <AlertDescription>{why()}</AlertDescription>
          </Alert>
          <TagsForm check={check} />
          <Button
            variant="outline"
            className="w-full"
            disabled={readAgain.isPending}
            onClick={() => readAgain.mutate(check.id, { onError })}
          >
            <RotateCcw className="mr-2 h-4 w-4" />
            {t('readAgain')}
          </Button>
        </>
      )}

      {result && (
        <>
          <Reasons result={result} />
          <Details check={check} result={result} />
          <PriceRow key={`${check.id}-${check.price}`} check={check} />
          <PriceSearch check={check} />
          <Outcome check={check} buy={<Buy check={check} />} />
          {/* The item, worn with the best match from the wardrobe */}
          <SeeItOnMe request={{ store_check_id: check.id }} />
          {!check.item_id && (
            <Button variant="ghost" size="sm" aria-expanded={editing} onClick={() => setEditing(!editing)}>
              <Pencil className="mr-2 h-4 w-4" />
              {t('correct')}
            </Button>
          )}
          {editing && !check.item_id && <TagsForm check={check} onSaved={() => setEditing(false)} />}
        </>
      )}
    </Card>
  );
}
