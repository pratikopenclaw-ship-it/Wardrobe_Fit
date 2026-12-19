'use client';

// FORK: edit the occasion rules (spec §4).
import { useState } from 'react';
import { ChevronDown, Loader2 } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import { SettingsHeader } from '@/components/laundry/settings-header';
import { ToggleChips } from '@/components/laundry/toggle-chips';
import { CATEGORY_VALUES } from '@/lib/generated/wardrobe-vocabulary';
import {
  useOccasionRules,
  useUpdateOccasionRule,
  type OccasionRule,
  type OccasionRuleEdits,
} from '@/lib/hooks/use-laundry';
import { useClothingColors, useClothingTypes, useOccasionLabel } from '@/lib/hooks/use-translated-constants';

const LEVELS = [1, 2, 3, 4, 5];

function OccasionForm({ rule, onDone }: { rule: OccasionRule; onDone: () => void }) {
  const t = useTranslations('laundry.occasionSettings');
  const ts = useTranslations('laundry.settings');
  const tCategory = useTranslations('laundry.categories');
  const update = useUpdateOccasionRule();
  const types = useClothingTypes();
  const colors = useClothingColors().map(({ value, name, hex }) => ({ value, label: name, hex }));
  const categories = CATEGORY_VALUES.map((value) => ({ value, label: tCategory(value) }));
  const [draft, setDraft] = useState<OccasionRuleEdits>({
    formality_min: rule.formality_min,
    formality_max: rule.formality_max,
    allowed_categories: rule.allowed_categories,
    preferred_categories: rule.preferred_categories,
    excluded_types: rule.excluded_types,
    preferred_color_families: rule.preferred_color_families,
    avoid_color_families: rule.avoid_color_families,
    notes: rule.notes ?? '',
    top_repeat_days: rule.top_repeat_days,
  });
  const set = (edits: OccasionRuleEdits) => setDraft((previous) => ({ ...previous, ...edits }));

  const lists = [
    ['allowed_categories', t('allowed'), categories],
    ['preferred_categories', t('preferred'), categories],
    ['preferred_color_families', t('preferredColors'), colors],
    ['avoid_color_families', t('avoidColors'), colors],
  ] as const;
  const level = (field: 'formality_min' | 'formality_max', label: string) => (
    <Select value={String(draft[field])} onValueChange={(value) => set({ [field]: Number(value) })}>
      <SelectTrigger aria-label={label} className="w-24">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {LEVELS.filter((n) =>
          field === 'formality_min' ? n <= (draft.formality_max ?? 5) : n >= (draft.formality_min ?? 1),
        ).map((n) => (
          <SelectItem key={n} value={String(n)}>{n}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  );

  return (
    <div className="space-y-4 border-t p-4">
      <div className="space-y-2">
        <Label>{t('formality')}</Label>
        <div className="flex gap-2">
          {level('formality_min', t('from'))}
          {level('formality_max', t('to'))}
        </div>
      </div>
      {lists.map(([field, label, options]) => (
        <div key={field} className="space-y-2">
          <Label>{label}</Label>
          <ToggleChips
            label={label}
            options={options}
            selected={draft[field] ?? []}
            onChange={(next) => set({ [field]: next })}
          />
        </div>
      ))}
      <div className="space-y-2">
        <Label>{t('excluded')}</Label>
        <ToggleChips
          label={t('excluded')}
          options={types.filter((type) => draft.excluded_types?.includes(type.value))}
          selected={draft.excluded_types ?? []}
          onChange={(next) => set({ excluded_types: next })}
        />
        <Select
          value=""
          onValueChange={(value) => set({ excluded_types: [...(draft.excluded_types ?? []), value] })}
        >
          <SelectTrigger aria-label={t('add')}>
            <SelectValue placeholder={t('add')} />
          </SelectTrigger>
          <SelectContent>
            {types
              .filter((type) => !draft.excluded_types?.includes(type.value))
              .map((type) => (
                <SelectItem key={type.value} value={type.value}>{type.label}</SelectItem>
              ))}
          </SelectContent>
        </Select>
      </div>
      <div className="space-y-2">
        <Label htmlFor={`repeat-${rule.key}`}>{t('topRepeat')}</Label>
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Input
            id={`repeat-${rule.key}`}
            type="number"
            inputMode="numeric"
            min={0}
            max={60}
            className="w-20"
            value={draft.top_repeat_days ?? 0}
            onChange={(e) =>
              set({ top_repeat_days: Math.min(60, Math.max(0, Math.trunc(Number(e.target.value)) || 0)) })
            }
          />
          {t('topRepeatUnit')}
        </div>
      </div>
      <div className="space-y-2">
        <Label htmlFor={`notes-${rule.key}`}>{t('notes')}</Label>
        <Textarea
          id={`notes-${rule.key}`}
          maxLength={500}
          value={draft.notes ?? ''}
          onChange={(e) => set({ notes: e.target.value })}
        />
      </div>
      <Button
        disabled={update.isPending}
        onClick={() =>
          update.mutate(
            // A preferred category that is no longer allowed would contradict itself.
            {
              key: rule.key,
              edits: {
                ...draft,
                notes: draft.notes?.trim() || null,
                preferred_categories: draft.preferred_categories?.filter((c) =>
                  draft.allowed_categories?.includes(c),
                ),
              },
            },
            {
              onSuccess: () => {
                toast.success(ts('saved'));
                onDone();
              },
              onError: () => toast.error(ts('saveError')),
            },
          )
        }
      >
        {update.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
        {ts('save')}
      </Button>
    </div>
  );
}

export default function OccasionSettingsPage() {
  const t = useTranslations('laundry.occasionSettings');
  const ts = useTranslations('laundry.settings');
  const occasionLabel = useOccasionLabel();
  const { data: rules, isLoading, isError } = useOccasionRules();
  const update = useUpdateOccasionRule();
  const [openKey, setOpenKey] = useState<string | null>(null);
  const groups: [string, OccasionRule[]][] = [
    [t('main'), (rules ?? []).filter((rule) => !rule.parent)],
    [t('special'), (rules ?? []).filter((rule) => rule.parent)],
  ];

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <SettingsHeader title={t('title')} description={t('description')} />
      {isError && (
        <Alert variant="destructive">
          <AlertDescription>{ts('loadError')}</AlertDescription>
        </Alert>
      )}
      {isLoading && <Loader2 className="mx-auto h-6 w-6 animate-spin" />}
      {groups.map(([title, group]) =>
        group.length === 0 ? null : (
          <section key={title} className="space-y-2">
            <h2 className="text-sm font-medium text-muted-foreground">{title}</h2>
            {group.map((rule) => {
              const name = occasionLabel(rule.key);
              const open = openKey === rule.key;
              return (
                <Card key={rule.key}>
                  <div className="flex items-center gap-3 p-4">
                    <button
                      type="button"
                      aria-expanded={open}
                      aria-label={t('edit', { name })}
                      className="flex min-w-0 flex-1 items-center gap-2 text-left"
                      onClick={() => setOpenKey(open ? null : rule.key)}
                    >
                      <ChevronDown className={`h-4 w-4 shrink-0 transition-transform ${open ? 'rotate-180' : ''}`} />
                      <span className="min-w-0">
                        <span className="block font-medium">{name}</span>
                        {rule.notes && (
                          <span className="block truncate text-xs text-muted-foreground">{rule.notes}</span>
                        )}
                      </span>
                    </button>
                    <Switch
                      aria-label={`${t('active')}: ${name}`}
                      checked={rule.is_active}
                      disabled={update.isPending}
                      onCheckedChange={(is_active) =>
                        update.mutate(
                          { key: rule.key, edits: { is_active } },
                          { onError: () => toast.error(ts('saveError')) },
                        )
                      }
                    />
                  </div>
                  {open && <OccasionForm rule={rule} onDone={() => setOpenKey(null)} />}
                </Card>
              );
            })}
          </section>
        ),
      )}
    </div>
  );
}
