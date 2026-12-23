'use client';

// FORK: what became of the check: bought, not bought (and why), or still open.
import { useState, type ReactNode } from 'react';
import { Loader2, Undo2, X } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useDescribeError } from '@/lib/errors';
import {
  NOT_BOUGHT_REASONS,
  useSetOutcome,
  type NotBoughtReason,
  type StoreCheck,
} from '@/lib/hooks/use-store-checks';
import { ChoiceChips } from './choice-chips';

/** `buy` is the "I bought it" button, which stays offered until the item is in the wardrobe. */
export function Outcome({ check, buy }: { check: StoreCheck; buy: ReactNode }) {
  const t = useTranslations('laundry.check');
  const describeError = useDescribeError();
  const setOutcome = useSetOutcome();
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState<NotBoughtReason | null>(null);
  const [note, setNote] = useState('');
  const onError = (error: unknown) => toast.error(describeError(error, t('error')));

  if (check.item_id) return <>{buy}</>;

  const save = () =>
    setOutcome.mutate(
      { id: check.id, outcome: 'not_bought', reason: reason ?? undefined, note: note.trim() || undefined },
      {
        onSuccess: () => {
          setAsking(false);
          toast.success(t('notBoughtSaved'));
        },
        onError,
      },
    );

  if (check.outcome === 'not_bought') {
    return (
      <div className="space-y-3">
        <div className="flex items-start justify-between gap-3 rounded-lg border p-3 text-sm">
          <div>
            <p className="font-medium">{t('notBought')}</p>
            {check.outcome_reason && (
              <p className="text-muted-foreground">
                {t(`reason.${check.outcome_reason}`)}
                {check.outcome_note ? `: ${check.outcome_note}` : ''}
              </p>
            )}
          </div>
          <Button
            variant="ghost"
            size="sm"
            disabled={setOutcome.isPending}
            onClick={() => setOutcome.mutate({ id: check.id, outcome: 'open' }, { onError })}
          >
            <Undo2 className="mr-2 h-4 w-4" />
            {t('undo')}
          </Button>
        </div>
        {buy}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {buy}
      {!asking ? (
        <Button variant="outline" className="w-full" onClick={() => setAsking(true)}>
          <X className="mr-2 h-4 w-4" />
          {t('didntBuy')}
        </Button>
      ) : (
        <div className="space-y-3 rounded-lg border p-3">
          <p className="text-sm font-medium">{t('whyNot')}</p>
          <ChoiceChips
            label={t('whyNot')}
            options={NOT_BOUGHT_REASONS.map((value) => ({ value, label: t(`reason.${value}`) }))}
            value={reason}
            onChange={setReason}
          />
          {reason === 'other' && (
            <div className="space-y-2">
              <Label htmlFor={`note-${check.id}`}>{t('reasonNote')}</Label>
              <Input
                id={`note-${check.id}`}
                maxLength={200}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            </div>
          )}
          <div className="grid grid-cols-2 gap-2">
            <Button variant="ghost" onClick={() => setAsking(false)}>
              {t('back')}
            </Button>
            <Button disabled={setOutcome.isPending} onClick={save}>
              {setOutcome.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t('saveNotBought')}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
