'use client';

// FORK: the price seen in the shop, added or changed after the verdict.
import { useState } from 'react';
import { Loader2, Pencil } from 'lucide-react';
import { useLocale, useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useDescribeError } from '@/lib/errors';
import { useUpdateCheck, type StoreCheck } from '@/lib/hooks/use-store-checks';

export const PRICE = /^\d{1,7}([.,]\d{1,2})?$/;

export function currencySymbol(locale: string, currency: string) {
  try {
    return (
      new Intl.NumberFormat(locale, { style: 'currency', currency })
        .formatToParts(0)
        .find((part) => part.type === 'currency')?.value ?? currency
    );
  } catch {
    return currency;
  }
}

export function useMoney(currency: string) {
  const locale = useLocale();
  return (value: number) => new Intl.NumberFormat(locale, { style: 'currency', currency }).format(value);
}

export function PriceRow({ check }: { check: StoreCheck }) {
  const t = useTranslations('laundry.check');
  const locale = useLocale();
  const money = useMoney(check.currency);
  const describeError = useDescribeError();
  const update = useUpdateCheck();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(check.price === null ? '' : String(check.price));
  const text = value.trim();
  const bad = text !== '' && !PRICE.test(text);
  const locked = Boolean(check.item_id);

  const save = () =>
    update.mutate(
      { id: check.id, price: text === '' ? null : text.replace(',', '.') },
      {
        onSuccess: () => setEditing(false),
        onError: (error) => toast.error(describeError(error, t('error'))),
      },
    );

  if (!editing) {
    return (
      <div className="flex items-center justify-between gap-3 text-sm">
        <span>
          <span className="text-muted-foreground">{t('priceLabel')}: </span>
          {check.price === null ? t('noPrice') : money(check.price)}
        </span>
        {!locked && (
          <Button variant="ghost" size="sm" onClick={() => setEditing(true)}>
            <Pencil className="mr-2 h-4 w-4" />
            {check.price === null ? t('addPrice') : t('changePrice')}
          </Button>
        )}
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <Label htmlFor={`price-${check.id}`}>
        {t('priceIn', { currency: currencySymbol(locale, check.currency) })}
      </Label>
      <div className="flex gap-2">
        <Input
          id={`price-${check.id}`}
          inputMode="decimal"
          autoFocus
          value={value}
          aria-invalid={bad}
          onChange={(e) => setValue(e.target.value)}
        />
        <Button disabled={bad || update.isPending} onClick={save}>
          {update.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
          {t('save')}
        </Button>
      </div>
      {bad && <p className="text-xs text-destructive">{t('badPrice')}</p>}
    </div>
  );
}
