'use client';

// FORK: "should I buy this?", for use in the shop (spec §11).
import { useState } from 'react';
import { Loader2 } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { CheckCard, useCheckName, VerdictBadge } from '@/components/check/check-card';
import { CheckPhoto } from '@/components/check/check-photo';
import { ChoiceChips } from '@/components/check/choice-chips';
import { NewCheck } from '@/components/check/new-check';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { useStoreChecks, useStoreChecksWith, type Outcome, type StoreCheck } from '@/lib/hooks/use-store-checks';

const FILTERS = ['all', 'open', 'bought', 'not_bought'] as const;
type Filter = (typeof FILTERS)[number];

function OutcomeBadge({ check }: { check: StoreCheck }) {
  const t = useTranslations('laundry.check');
  if (check.status !== 'done') {
    return <span className="text-xs text-muted-foreground">{t(`state.${check.status}`)}</span>;
  }
  return (
    <span className="text-xs text-muted-foreground">{t(`outcome.${check.outcome}`)}</span>
  );
}

export default function CheckPage() {
  const t = useTranslations('laundry.check');
  const nameOf = useCheckName();
  const checks = useStoreChecks();
  const [openId, setOpenId] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>('all');
  const filtered = useStoreChecksWith(filter === 'all' ? null : (filter as Outcome));
  const open = checks.data?.find((check) => check.id === openId);
  const history = filter === 'all' ? checks.data : filtered.data;
  const others = history?.filter((check) => check.id !== openId) ?? [];
  const anyChecks = (checks.data?.length ?? 0) > (open ? 1 : 0);

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{t('title')}</h1>
        <p className="text-muted-foreground">{t('subtitle')}</p>
      </div>
      {open && <CheckCard key={open.id} check={open} onDeleted={() => setOpenId(null)} />}
      <NewCheck onCreated={(check) => setOpenId(check.id)} />
      {checks.isLoading && <Loader2 className="mx-auto h-6 w-6 animate-spin" />}
      {checks.isError && (
        <Alert variant="destructive">
          <AlertDescription>{t('loadError')}</AlertDescription>
        </Alert>
      )}
      {anyChecks && (
        <section aria-labelledby="earlier" className="space-y-2">
          <h2 id="earlier" className="text-lg font-semibold">{t('earlier')}</h2>
          <ChoiceChips
            label={t('filter')}
            options={FILTERS.map((value) => ({ value, label: t(`filters.${value}`) }))}
            value={filter}
            onChange={setFilter}
          />
          {filter !== 'all' && filtered.isLoading && <Loader2 className="mx-auto h-5 w-5 animate-spin" />}
          {others.length === 0 && !(filter !== 'all' && filtered.isLoading) && (
            <p className="text-sm text-muted-foreground">{t('noneHere')}</p>
          )}
          <ul className={others.length > 0 ? 'divide-y rounded-lg border' : 'hidden'}>
            {others.map((check) => (
              <li key={check.id}>
                <button
                  type="button"
                  className="flex w-full items-center gap-3 p-3 text-left hover:bg-muted"
                  onClick={() => {
                    setOpenId(check.id);
                    window.scrollTo({ top: 0 });
                  }}
                >
                  <CheckPhoto id={check.id} alt="" className="h-12 w-12" />
                  <span className="min-w-0 flex-1 truncate text-sm">{nameOf(check)}</span>
                  <OutcomeBadge check={check} />
                  {check.result && <VerdictBadge verdict={check.result.verdict} />}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
