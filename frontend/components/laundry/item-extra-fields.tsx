'use client';

// FORK: edit and read views of the spec §3 fields in the item dialog.
import { useMemo } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { ToggleChips } from '@/components/laundry/toggle-chips';
import { CARE_VALUES, CATEGORY_VALUES } from '@/lib/generated/wardrobe-vocabulary';
import { useSendToLaundry } from '@/lib/hooks/use-laundry';
import { useUpdateItem } from '@/lib/hooks/use-items';
import { useColorLabel, useOccasionLabel, useOccasionOptions } from '@/lib/hooks/use-translated-constants';
import type { ItemExtra } from '@/lib/item-extra';
import type { Item } from '@/lib/types';
import { formatDate } from '@/lib/utils';

const FROM_RULE = '__rule__';

export function ItemExtraEditor({
  draft,
  onChange,
}: {
  draft: ItemExtra;
  onChange: (next: ItemExtra) => void;
}) {
  const t = useTranslations('laundry.item');
  const tCategory = useTranslations('laundry.categories');
  const tCare = useTranslations('laundry.care');
  const occasions = useOccasionOptions(draft.occasions);

  return (
    <>
      <div className="space-y-2">
        <Label htmlFor="item-category">{t('category')}</Label>
        <Select value={draft.category} onValueChange={(category) => onChange({ ...draft, category })}>
          <SelectTrigger id="item-category">
            <SelectValue placeholder={t('none')} />
          </SelectTrigger>
          <SelectContent>
            {CATEGORY_VALUES.map((value) => (
              <SelectItem key={value} value={value}>{tCategory(value)}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className="space-y-2">
        <Label>{t('occasions')}</Label>
        <ToggleChips
          label={t('occasions')}
          options={occasions}
          selected={draft.occasions}
          onChange={(next) => onChange({ ...draft, occasions: next })}
        />
      </div>
      <div className="space-y-2">
        <Label htmlFor="item-care">{t('care')}</Label>
        <Select
          value={draft.care || FROM_RULE}
          onValueChange={(care) => onChange({ ...draft, care: care === FROM_RULE ? '' : care })}
        >
          <SelectTrigger id="item-care">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={FROM_RULE}>{t('careFromRule')}</SelectItem>
            {CARE_VALUES.map((value) => (
              <SelectItem key={value} value={value}>{tCare(value)}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-2">
          <Label htmlFor="item-purchase-date">{t('purchaseDate')}</Label>
          <Input
            id="item-purchase-date"
            type="date"
            value={draft.purchase_date}
            onChange={(e) => onChange({ ...draft, purchase_date: e.target.value })}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="item-purchase-price">{t('purchasePrice')}</Label>
          <Input
            id="item-purchase-price"
            type="number"
            min={0}
            step="0.01"
            inputMode="decimal"
            value={draft.purchase_price}
            onChange={(e) => onChange({ ...draft, purchase_price: e.target.value })}
          />
        </div>
      </div>
    </>
  );
}

export function ReviewNotice({ item }: { item: Item }) {
  const t = useTranslations('laundry.item');
  const updateItem = useUpdateItem();
  if (!item.needs_review || item.status !== 'ready') return null;
  return (
    <div className="flex items-center justify-between gap-3 rounded-md border border-blue-500/40 bg-blue-500/10 p-3 text-sm">
      <p>{t('review')}</p>
      <Button
        size="sm"
        variant="outline"
        disabled={updateItem.isPending}
        onClick={() => updateItem.mutate({ id: item.id, data: { needs_review: false } })}
      >
        {t('looksGood')}
      </Button>
    </div>
  );
}

export function ItemExtraView({ item }: { item: Item }) {
  const t = useTranslations('laundry.item');
  const tCategory = useTranslations('laundry.categories');
  const tCare = useTranslations('laundry.care');
  const locale = useLocale();
  const colorLabel = useColorLabel();
  const occasionLabel = useOccasionLabel();
  const colors = item.color_details ?? [];

  const rows = useMemo(() => {
    const list: [string, string][] = [];
    if (item.category) list.push([t('category'), tCategory(item.category)]);
    if (item.formality_level) {
      list.push([t('formality'), t('formalityLevel', { level: item.formality_level })]);
    }
    if (item.occasions?.length) {
      list.push([t('occasions'), item.occasions.map(occasionLabel).join(', ')]);
    }
    if (item.effective_care) list.push([t('care'), tCare(item.effective_care)]);
    if (item.purchase_date) list.push([t('purchaseDate'), formatDate(item.purchase_date, locale)]);
    if (item.purchase_price != null) {
      list.push([t('purchasePrice'), Number(item.purchase_price).toLocaleString(locale)]);
    }
    return list;
  }, [item, locale, occasionLabel, t, tCare, tCategory]);

  if (!rows.length && !colors.length) return null;
  return (
    <div className="space-y-2 border-t pt-2 text-sm">
      {colors.length > 0 && (
        <ul aria-label={t('colors')} className="flex flex-wrap gap-x-3 gap-y-1">
          {colors.map((color) => (
            <li key={color.family} className="flex items-center gap-1.5">
              <span
                className="h-4 w-4 rounded-full border"
                style={color.hex ? { backgroundColor: color.hex } : undefined}
              />
              {colorLabel(color.family)}
              {color.share != null && <span className="text-muted-foreground">{color.share}%</span>}
            </li>
          ))}
        </ul>
      )}
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-muted-foreground">{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export function SendToLaundryButton({ item }: { item: Item }) {
  const t = useTranslations('laundry.item');
  const send = useSendToLaundry();
  const sent = !item.sent_to_laundry;
  const alreadyThere = item.wardrobe_status === 'laundry' || item.wardrobe_status === 'dry_clean';
  if (sent && alreadyThere) return null;
  return (
    <Button
      variant="outline"
      size="sm"
      className="h-7 text-xs"
      disabled={send.isPending}
      onClick={() =>
        send.mutate(
          { itemIds: [item.id], sent },
          {
            onSuccess: () => toast.success(t(sent ? 'sent' : 'takenOut')),
            onError: () => toast.error(t('sendError')),
          },
        )
      }
    >
      {t(sent ? 'send' : 'takeOut')}
    </Button>
  );
}
