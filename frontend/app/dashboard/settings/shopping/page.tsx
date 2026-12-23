'use client';

// FORK: edit the essentials and the stores (spec §8 and §10).
import type { ReactNode } from 'react';
import { Loader2 } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { EntryList } from '@/components/gaps/entry-list';
import { SettingsHeader } from '@/components/laundry/settings-header';
import { ToggleChips } from '@/components/laundry/toggle-chips';
import { FORMALITY_VALUES, PATTERN_VALUES } from '@/lib/generated/garment-vocabulary';
import {
  COUNTRIES,
  STORE_CATEGORIES,
  useEssentials,
  useStores,
  type EssentialFields,
  type StoreFields,
} from '@/lib/hooks/use-gaps';
import { usePriceSearchUsage } from '@/lib/hooks/use-store-checks';
import {
  useClothingColors,
  useClothingTypes,
  useFormalityLabel,
  usePatternLabel,
} from '@/lib/hooks/use-translated-constants';

const ANY = 'any';
const BLANK_ESSENTIAL: EssentialFields = {
  name: '', types: [], subtype: null, colors: [], pattern: null, formality: 'smart-casual',
};
const BLANK_STORE: StoreFields = { name: '', country: 'DE', search_url: '', categories: ['western'] };

// The server checks the address again.
const isSearchUrl = (url: string) =>
  url.trim().startsWith('https://') && url.split('{query}').length === 2;

function Field({ id, label, children }: { id?: string; label: string; children: ReactNode }) {
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      {children}
    </div>
  );
}

function Choice({
  label, value, options, onChange,
}: {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
}) {
  return (
    <Field label={label}>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger aria-label={label}>
          <SelectValue placeholder={label} />
        </SelectTrigger>
        <SelectContent>
          {options.map((option) => (
            <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>
          ))}
        </SelectContent>
      </Select>
    </Field>
  );
}

export default function ShoppingSettingsPage() {
  const t = useTranslations('laundry.shopping');
  const ts = useTranslations('laundry.settings');
  const tGaps = useTranslations('laundry.gaps');
  const essentials = useEssentials();
  const stores = useStores();
  const types = useClothingTypes();
  const colors = useClothingColors().map(({ value, name, hex }) => ({ value, label: name, hex }));
  const formalityLabel = useFormalityLabel();
  const patternLabel = usePatternLabel();
  const labelOf = (options: { value: string; label: string }[], values: string[]) =>
    values.map((value) => options.find((option) => option.value === value)?.label ?? value).join(', ');
  const categories = STORE_CATEGORIES.map((value) => ({ value, label: t(`storeCategories.${value}`) }));
  const countries = COUNTRIES.map((value) => ({ value, label: tGaps(`country.${value}`) }));

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <SettingsHeader title={t('title')} description={t('description')} />
      {(essentials.isError || stores.isError) && (
        <Alert variant="destructive">
          <AlertDescription>{ts('loadError')}</AlertDescription>
        </Alert>
      )}
      {(essentials.isLoading || stores.isLoading) && <Loader2 className="mx-auto h-6 w-6 animate-spin" />}
      <PriceSearchUsageCard />
      {essentials.data && (
        <EntryList
          path="/essentials"
          title={t('essentials')}
          entries={essentials.data}
          detail={(entry) =>
            [labelOf(types, entry.types), labelOf(colors, entry.colors) || t('anyColor')].join(' · ')
          }
          blank={BLANK_ESSENTIAL}
          fieldsOf={({ name, types, subtype, colors, pattern, formality }) => ({
            name, types, subtype, colors, pattern, formality,
          })}
          isValid={(draft) => draft.name.trim() !== '' && draft.types.length > 0}
          renderForm={(draft, set, id) => (
            <>
              <Field id={`name-${id}`} label={t('name')}>
                <Input id={`name-${id}`} maxLength={100} value={draft.name} onChange={(e) => set({ name: e.target.value })} />
              </Field>
              <Field label={t('types')}>
                <ToggleChips
                  label={t('types')}
                  options={types.filter((type) => draft.types.includes(type.value))}
                  selected={draft.types}
                  onChange={(next) => set({ types: next })}
                />
                <Select value="" onValueChange={(value) => set({ types: [...draft.types, value] })}>
                  <SelectTrigger aria-label={t('addType')}>
                    <SelectValue placeholder={t('addType')} />
                  </SelectTrigger>
                  <SelectContent>
                    {types.filter((type) => !draft.types.includes(type.value)).map((type) => (
                      <SelectItem key={type.value} value={type.value}>{type.label}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Field>
              <Field id={`subtype-${id}`} label={t('subtype')}>
                <Input
                  id={`subtype-${id}`}
                  maxLength={50}
                  value={draft.subtype ?? ''}
                  onChange={(e) => set({ subtype: e.target.value.trim() ? e.target.value : null })}
                />
              </Field>
              <Field label={t('colors')}>
                <ToggleChips
                  label={t('colors')}
                  options={colors}
                  selected={draft.colors}
                  onChange={(next) => set({ colors: next })}
                />
              </Field>
              <Choice
                label={t('pattern')}
                value={draft.pattern ?? ANY}
                options={[
                  { value: ANY, label: t('anyPattern') },
                  ...PATTERN_VALUES.map((value) => ({ value, label: patternLabel(value) })),
                ]}
                onChange={(value) => set({ pattern: value === ANY ? null : value })}
              />
              <Choice
                label={t('formality')}
                value={draft.formality}
                options={FORMALITY_VALUES.map((value) => ({ value, label: formalityLabel(value) }))}
                onChange={(value) => set({ formality: value })}
              />
            </>
          )}
        />
      )}
      {stores.data && (
        <EntryList
          path="/stores"
          title={t('stores')}
          entries={stores.data}
          detail={(entry) =>
            [labelOf(countries, [entry.country]), labelOf(categories, entry.categories)].join(' · ')
          }
          blank={BLANK_STORE}
          fieldsOf={({ name, country, search_url, categories }) => ({ name, country, search_url, categories })}
          isValid={(draft) =>
            draft.name.trim() !== '' && draft.categories.length > 0 && isSearchUrl(draft.search_url)
          }
          renderForm={(draft, set, id) => (
            <>
              <Field id={`name-${id}`} label={t('name')}>
                <Input id={`name-${id}`} maxLength={100} value={draft.name} onChange={(e) => set({ name: e.target.value })} />
              </Field>
              <Choice
                label={t('country')}
                value={draft.country}
                options={countries}
                onChange={(value) => set({ country: value })}
              />
              <Field id={`url-${id}`} label={t('url')}>
                <Input
                  id={`url-${id}`}
                  type="url"
                  maxLength={500}
                  value={draft.search_url}
                  onChange={(e) => set({ search_url: e.target.value })}
                />
                <p className="text-xs text-muted-foreground">{t('urlHint', { marker: '{query}' })}</p>
              </Field>
              <Field label={t('sells')}>
                <ToggleChips
                  label={t('sells')}
                  options={categories}
                  selected={draft.categories}
                  onChange={(next) => set({ categories: next })}
                />
              </Field>
            </>
          )}
        />
      )}
    </div>
  );
}

/** FORK (Phase 4b): "find it cheaper online" in the shop check, and what it spent this month. */
function PriceSearchUsageCard() {
  const t = useTranslations('laundry.shopping.priceSearch');
  const usage = usePriceSearchUsage();
  if (!usage.data) return null;
  const { available, used, limit } = usage.data;
  return (
    <Card className="space-y-1 p-4">
      <h2 className="font-semibold">{t('title')}</h2>
      {available ? (
        <>
          <p className="text-sm">{t('used', { used, limit })}</p>
          <p className="text-xs text-muted-foreground">{t('usedHint')}</p>
        </>
      ) : (
        <p className="text-sm text-muted-foreground">{t('off', { key: 'SERPAPI_API_KEY' })}</p>
      )}
    </Card>
  );
}
