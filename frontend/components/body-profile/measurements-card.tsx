'use client';

// FORK
import { useState } from 'react';
import { Loader2 } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useDescribeError } from '@/lib/errors';
import { useSaveMeasurements, type BodyProfile } from '@/lib/hooks/use-body-profile';

const FIELDS = [
  ['height', 'cm'],
  ['weight', 'kg'],
  ['neck', 'cm'],
  ['shoulder', 'cm'],
  ['chest', 'cm'],
  ['waist', 'cm'],
  ['hips', 'cm'],
  ['sleeve', 'cm'],
  ['inseam', 'cm'],
  ['shoe_size_eu', 'EU'],
  ['shoe_size_uk', 'UK'],
] as const;
const SIZES = ['shirt_size', 'pants_size'] as const;

export function MeasurementsCard({ profile }: { profile: BodyProfile }) {
  const t = useTranslations('laundry.profile');
  const describeError = useDescribeError();
  const save = useSaveMeasurements();
  const [draft, setDraft] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(profile.measurements).map(([key, value]) => [key, String(value)])),
  );
  const set = (key: string, value: string) => setDraft((previous) => ({ ...previous, [key]: value }));

  const submit = () => {
    const body: Record<string, number | string> = {};
    for (const [key] of FIELDS) {
      const text = (draft[key] ?? '').trim().replace(',', '.');
      if (!text) continue;
      const value = Number(text);
      if (!(value > 0)) {
        toast.error(t('notANumber', { field: t(`fields.${key}`) }));
        return;
      }
      body[key] = value;
    }
    for (const key of SIZES) if (draft[key]?.trim()) body[key] = draft[key].trim();
    save.mutate(body, {
      onSuccess: () => toast.success(t('saved')),
      onError: (error) => toast.error(describeError(error, t('saveError'))),
    });
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('measurements')}</CardTitle>
        <CardDescription>{t('measurementsHint')}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {FIELDS.map(([key, unit]) => (
            <div key={key} className="space-y-1">
              <Label htmlFor={`measure-${key}`}>{t(`fields.${key}`)}</Label>
              <div className="flex items-center gap-2">
                <Input
                  id={`measure-${key}`}
                  inputMode="decimal"
                  value={draft[key] ?? ''}
                  onChange={(e) => set(key, e.target.value)}
                />
                <span className="w-6 shrink-0 text-xs text-muted-foreground">{unit}</span>
              </div>
            </div>
          ))}
          {SIZES.map((key) => (
            <div key={key} className="space-y-1">
              <Label htmlFor={`measure-${key}`}>{t(`fields.${key}`)}</Label>
              <Input
                id={`measure-${key}`}
                maxLength={20}
                value={draft[key] ?? ''}
                onChange={(e) => set(key, e.target.value)}
              />
            </div>
          ))}
        </div>
        <Button onClick={submit} disabled={save.isPending}>
          {save.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
          {t('saveMeasurements')}
        </Button>
      </CardContent>
    </Card>
  );
}
