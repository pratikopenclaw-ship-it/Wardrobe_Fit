'use client';

// FORK: say what the item is, when no AI could or when it was wrong.
import { useState } from 'react';
import { Loader2 } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { useDescribeError } from '@/lib/errors';
import { FIT_VALUES, FORMALITY_VALUES, PATTERN_VALUES } from '@/lib/generated/garment-vocabulary';
import { useUpdateCheck, type CheckTags, type StoreCheck } from '@/lib/hooks/use-store-checks';
import {
  useClothingColors,
  useClothingTypes,
  useFitLabel,
  useFormalityLabel,
  usePatternLabel,
} from '@/lib/hooks/use-translated-constants';

const UNSURE = 'unsure';

export function TagsForm({ check, onSaved }: { check: StoreCheck; onSaved?: () => void }) {
  const t = useTranslations('laundry.check');
  const describeError = useDescribeError();
  const update = useUpdateCheck();
  const types = useClothingTypes();
  const colors = useClothingColors().map(({ value, name }) => ({ value, label: name }));
  const patternLabel = usePatternLabel();
  const formalityLabel = useFormalityLabel();
  const fitLabel = useFitLabel();
  const known = (value: string | null, options: { value: string }[]) =>
    options.some((option) => option.value === value) ? value : null;
  const [tags, setTags] = useState<CheckTags>({
    ...check.tags,
    type: known(check.tags.type, types),
    primary_color: known(check.tags.primary_color, colors),
  });

  const fields: { key: keyof CheckTags; options: { value: string; label: string }[]; optional?: boolean }[] = [
    { key: 'type', options: types },
    { key: 'primary_color', options: colors },
    { key: 'pattern', options: PATTERN_VALUES.map((value) => ({ value, label: patternLabel(value) })), optional: true },
    { key: 'formality', options: FORMALITY_VALUES.map((value) => ({ value, label: formalityLabel(value) })), optional: true },
    { key: 'fit', options: FIT_VALUES.map((value) => ({ value, label: fitLabel(value) })), optional: true },
  ];

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        {fields.map(({ key, options, optional }) => (
          <div key={key} className="space-y-2">
            <Label>{t(`fields.${key}`)}</Label>
            <Select
              value={tags[key] ?? (optional ? UNSURE : '')}
              onValueChange={(value) => setTags((old) => ({ ...old, [key]: value === UNSURE ? null : value }))}
            >
              <SelectTrigger aria-label={t(`fields.${key}`)}>
                <SelectValue placeholder={t('pick')} />
              </SelectTrigger>
              <SelectContent>
                {optional && <SelectItem value={UNSURE}>{t('unsure')}</SelectItem>}
                {options.map(({ value, label }) => (
                  <SelectItem key={value} value={value}>{label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        ))}
      </div>
      <Button
        className="w-full"
        disabled={!tags.type || !tags.primary_color || update.isPending}
        onClick={() =>
          update.mutate(
            { id: check.id, tags },
            { onSuccess: onSaved, onError: (error) => toast.error(describeError(error, t('error'))) },
          )
        }
      >
        {update.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
        {t('getVerdict')}
      </Button>
    </div>
  );
}
