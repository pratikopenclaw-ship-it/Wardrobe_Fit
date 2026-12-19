'use client';

// FORK: shape, colouring and palette. Nothing counts before "Use this profile".
import { useState } from 'react';
import { Check, Loader2, Plus, ThumbsDown, X } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { useDescribeError } from '@/lib/errors';
import {
  CONTRASTS,
  DEPTHS,
  SHAPES,
  UNDERTONES,
  loadPalette,
  useConfirmProfile,
  type BodyProfile,
  type NamedColor,
  type ProfileValues,
} from '@/lib/hooks/use-body-profile';

const MAX_COLORS = 24;
const RATIOS = ['chest_waist', 'shoulder_waist', 'hip_chest'] as const;
const TRAITS = [
  ['skin_depth', DEPTHS],
  ['undertone', UNDERTONES],
  ['contrast', CONTRASTS],
] as const;

function Swatches({ label, colors, onChange }: {
  label: string;
  colors: NamedColor[];
  onChange: (next: NamedColor[]) => void;
}) {
  const t = useTranslations('laundry.profile');
  const edit = (index: number, change: Partial<NamedColor>) =>
    onChange(colors.map((color, i) => (i === index ? { ...color, ...change } : color)));
  return (
    <div className="space-y-2">
      <Label>{label}</Label>
      <div className="grid gap-2 sm:grid-cols-2">
        {colors.map((color, index) => (
          <div key={index} className="flex items-center gap-2">
            <input
              type="color"
              value={color.hex}
              aria-label={t('colors.pick', { name: color.name })}
              className="h-9 w-9 shrink-0 cursor-pointer rounded border bg-transparent p-0.5"
              onChange={(e) => edit(index, { hex: e.target.value })}
            />
            <Input
              value={color.name}
              maxLength={40}
              aria-label={t('colors.name')}
              onChange={(e) => edit(index, { name: e.target.value })}
            />
            <Button
              variant="ghost"
              size="icon"
              aria-label={t('colors.remove', { name: color.name })}
              onClick={() => onChange(colors.filter((_, i) => i !== index))}
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        ))}
      </div>
      {colors.length < MAX_COLORS && (
        <Button
          variant="outline"
          size="sm"
          onClick={() => onChange([...colors, { name: t('colors.new'), hex: '#808080' }])}
        >
          <Plus className="mr-1 h-4 w-4" />
          {t('colors.add')}
        </Button>
      )}
    </div>
  );
}

export function ProfileCard({ profile }: { profile: BodyProfile }) {
  const t = useTranslations('laundry.profile');
  const describeError = useDescribeError();
  const confirm = useConfirmProfile();
  const [values, setValues] = useState<ProfileValues>(profile.draft ?? profile.values);
  const [season, setSeason] = useState(profile.draft ? profile.draft_season : profile.season);
  const set = (change: Partial<ProfileValues>) => setValues((previous) => ({ ...previous, ...change }));
  const { skin_depth, undertone, contrast } = values;
  const advice = profile.advice.filter((entry) => entry.shape === values.shape);

  const fillPalette = async () => {
    if (!skin_depth || !undertone || !contrast) return;
    try {
      const palette = await loadPalette({ skin_depth, undertone, contrast });
      set({ best_colors: palette.best_colors, avoid_colors: palette.avoid_colors });
      setSeason(palette.season);
    } catch (error) {
      toast.error(describeError(error, t('colors.error')));
    }
  };

  const choice = (field: 'shape' | 'skin_depth' | 'undertone' | 'contrast', options: readonly string[]) => (
    <div key={field} className="space-y-1">
      <Label>{t(`traits.${field}`)}</Label>
      <Select
        value={values[field] ?? ''}
        onValueChange={(value) => set({ [field]: value } as Partial<ProfileValues>)}
      >
        <SelectTrigger aria-label={t(`traits.${field}`)}>
          <SelectValue placeholder={t('choose')} />
        </SelectTrigger>
        <SelectContent>
          {options.map((option) => (
            <SelectItem key={option} value={option}>{t(`${field}.${option}`)}</SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('profile')}</CardTitle>
        <CardDescription>
          {profile.confirmed_at ? t('inUse') : t('notInUse')}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {profile.draft && (
          <Alert>
            <AlertDescription>{t('draft')}</AlertDescription>
          </Alert>
        )}
        {choice('shape', SHAPES)}
        {Object.keys(profile.ratios).length > 0 && (
          <div className="rounded-lg border p-3 text-sm text-muted-foreground">
            {RATIOS.map((name) =>
              profile.ratios[name] === undefined ? null : (
                <p key={name}>{t(`ratios.${name}`)}: {profile.ratios[name]!.toFixed(2)}</p>
              ),
            )}
            {profile.measured_shape && (
              <p>{t('measuredShape', { shape: t(`shape.${profile.measured_shape}`) })}</p>
            )}
          </div>
        )}
        {advice.length > 0 && (
          <ul className="space-y-1 text-sm">
            {advice.map((entry) => (
              <li key={entry.advice} className="flex gap-2">
                {entry.good ? (
                  <Check className="mt-0.5 h-4 w-4 shrink-0 text-green-600" aria-label={t('good')} />
                ) : (
                  <ThumbsDown className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-label={t('bad')} />
                )}
                {entry.advice}
              </li>
            ))}
          </ul>
        )}
        <div className="grid gap-3 sm:grid-cols-3">
          {TRAITS.map(([field, options]) => choice(field, options))}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {season && <p className="text-sm">{t('season', { season: t(`seasons.${season}`) })}</p>}
          <Button
            variant="outline"
            size="sm"
            disabled={!skin_depth || !undertone || !contrast}
            onClick={fillPalette}
          >
            {t('colors.fill')}
          </Button>
        </div>
        <Swatches label={t('colors.best')} colors={values.best_colors} onChange={(best_colors) => set({ best_colors })} />
        <Swatches label={t('colors.avoid')} colors={values.avoid_colors} onChange={(avoid_colors) => set({ avoid_colors })} />
        <Button
          className="w-full"
          disabled={confirm.isPending}
          onClick={() =>
            confirm.mutate(values, {
              onSuccess: () => toast.success(t('confirmed')),
              onError: (error) => toast.error(describeError(error, t('saveError'))),
            })
          }
        >
          {confirm.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
          {t('use')}
        </Button>
      </CardContent>
    </Card>
  );
}
