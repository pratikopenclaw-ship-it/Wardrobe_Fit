'use client';

// FORK: what is missing and what matches nothing (spec §8 and §9).
import Link from 'next/link';
import { Loader2, RefreshCw, Settings2 } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { CoverageCard } from '@/components/gaps/coverage-card';
import { GapList } from '@/components/gaps/gap-list';
import { ReuseListView } from '@/components/gaps/reuse-list';
import { useGapReport, useReuseList } from '@/lib/hooks/use-gaps';

export default function GapsPage() {
  const t = useTranslations('laundry.gaps');
  const report = useGapReport();
  const reuse = useReuseList();
  const fetching = report.isFetching || reuse.isFetching;
  const count = reuse.data?.candidates.length ?? 0;

  const state = (query: { isLoading: boolean; isError: boolean }) => (
    <>
      {query.isLoading && <Loader2 className="mx-auto h-6 w-6 animate-spin" />}
      {query.isError && (
        <Alert variant="destructive">
          <AlertDescription>{t('loadError')}</AlertDescription>
        </Alert>
      )}
    </>
  );

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">{t('title')}</h1>
          <p className="text-muted-foreground">{t('subtitle')}</p>
        </div>
        <div className="flex shrink-0 gap-2">
          <Button asChild variant="outline" size="icon">
            <Link href="/dashboard/settings/shopping" aria-label={t('settings')}>
              <Settings2 className="h-4 w-4" />
            </Link>
          </Button>
          <Button
            variant="outline"
            size="icon"
            aria-label={t('refresh')}
            disabled={fetching}
            onClick={() => {
              report.refetch();
              reuse.refetch();
            }}
          >
            <RefreshCw className={`h-4 w-4 ${fetching ? 'animate-spin' : ''}`} />
          </Button>
        </div>
      </div>

      <Tabs defaultValue="missing">
        <TabsList className="grid w-full grid-cols-2">
          <TabsTrigger value="missing">{t('tabMissing')}</TabsTrigger>
          <TabsTrigger value="reuse">{count ? t('tabReuseCount', { count }) : t('tabReuse')}</TabsTrigger>
        </TabsList>
        <TabsContent value="missing" className="mt-6 space-y-6">
          {state(report)}
          {report.data && (
            <>
              <CoverageCard report={report.data} />
              <GapList report={report.data} />
            </>
          )}
        </TabsContent>
        <TabsContent value="reuse" className="mt-6">
          {state(reuse)}
          {reuse.data && <ReuseListView list={reuse.data} />}
        </TabsContent>
      </Tabs>
    </div>
  );
}
