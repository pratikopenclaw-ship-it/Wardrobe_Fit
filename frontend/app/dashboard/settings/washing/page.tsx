'use client';

// FORK: edit wash limits, care and the region (spec §7).
import { useState } from 'react';
import { Loader2 } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { SettingsHeader } from '@/components/laundry/settings-header';
import { CARE_VALUES } from '@/lib/generated/wardrobe-vocabulary';
import {
  useUpdateWardrobeSettings,
  useUpdateWashRule,
  useWardrobeSettings,
  useWashRules,
  type WashRule,
} from '@/lib/hooks/use-laundry';
import { useSubtypeLabel, useTypeLabel } from '@/lib/hooks/use-translated-constants';

const REGIONS = ['DE', 'IN'] as const;

// The same rounding as climate_limit in backend/app/services/wash_rules.py. Worked out in
// hundredths, because 2.5 * 0.6 and friends are not exact in floating point.
export function climateLimit(limit: number, multiplier: number): number {
  if (limit <= 0) return 0;
  return Math.max(1, Math.floor((limit * Math.round(multiplier * 100) + 50) / 100));
}

// Saved on blur or Enter; an invalid value goes back to the stored one.
function NumberField({
  label,
  value,
  min,
  max,
  step,
  onSave,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  onSave: (value: number) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const commit = () => {
    const next = Number(draft);
    const valid =
      draft !== null &&
      draft.trim() !== '' &&
      next >= min &&
      next <= max &&
      Math.abs(next / step - Math.round(next / step)) < 1e-6;
    if (valid && next !== value) onSave(next);
    setDraft(null);
  };
  return (
    <Input
      type="number"
      aria-label={label}
      className="w-20"
      min={min}
      max={max}
      step={step}
      value={draft ?? String(value)}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
    />
  );
}

export default function WashSettingsPage() {
  const t = useTranslations('laundry.washSettings');
  const ts = useTranslations('laundry.settings');
  const tCare = useTranslations('laundry.care');
  const tCategory = useTranslations('laundry.categories');
  const typeLabel = useTypeLabel();
  const subtypeLabel = useSubtypeLabel();
  const rules = useWashRules();
  const settings = useWardrobeSettings();
  const updateRule = useUpdateWashRule();
  const updateSettings = useUpdateWardrobeSettings();

  const region = settings.data?.region;
  const multiplier = settings.data?.climates.find((c) => c.region === region)?.multiplier ?? 1;
  const feedback = {
    onSuccess: () => toast.success(ts('saved')),
    onError: () => toast.error(ts('saveError')),
  };
  const ruleName = (rule: WashRule) =>
    rule.category
      ? tCategory(rule.category)
      : [typeLabel(rule.type ?? ''), rule.subtype && subtypeLabel(rule.subtype)].filter(Boolean).join(', ');

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <SettingsHeader title={t('title')} description={t('description')} />
      {(rules.isError || settings.isError) && (
        <Alert variant="destructive">
          <AlertDescription>{ts('loadError')}</AlertDescription>
        </Alert>
      )}
      {(rules.isLoading || settings.isLoading) && <Loader2 className="mx-auto h-6 w-6 animate-spin" />}

      {settings.data && (
        <Card className="space-y-4 p-4">
          <div className="space-y-2">
            <Label htmlFor="region">{t('region')}</Label>
            <Select
              value={region}
              disabled={updateSettings.isPending}
              onValueChange={(next) => updateSettings.mutate({ region: next }, feedback)}
            >
              <SelectTrigger id="region">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {REGIONS.map((value) => (
                  <SelectItem key={value} value={value}>{t(value)}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label>{t('multiplier')}</Label>
            <NumberField
              label={t('multiplier')}
              value={multiplier}
              min={0.1}
              max={3}
              step={0.05}
              onSave={(next) => updateSettings.mutate({ multiplier: next }, feedback)}
            />
            <p className="text-xs text-muted-foreground">{t('multiplierHint')}</p>
          </div>
        </Card>
      )}

      {rules.data && settings.data && (
        <Card className="divide-y">
          {rules.data.map((rule) => {
            const name = ruleName(rule);
            return (
              <div key={rule.id} className="flex flex-wrap items-center gap-3 p-3">
                <div className="min-w-32 flex-1">
                  <p className="text-sm font-medium">{name}</p>
                  <p className="text-xs text-muted-foreground">
                    {t('effective', { count: climateLimit(rule.wear_limit, multiplier) })}
                  </p>
                </div>
                <NumberField
                  label={t('limit', { name })}
                  value={rule.wear_limit}
                  min={0}
                  max={365}
                  step={1}
                  onSave={(wear_limit) => updateRule.mutate({ id: rule.id, edits: { wear_limit } }, feedback)}
                />
                <Select
                  value={rule.care}
                  onValueChange={(care) => updateRule.mutate({ id: rule.id, edits: { care } }, feedback)}
                >
                  <SelectTrigger aria-label={t('careFor', { name })} className="w-36">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {CARE_VALUES.map((value) => (
                      <SelectItem key={value} value={value}>{tCare(value)}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            );
          })}
        </Card>
      )}
    </div>
  );
}
