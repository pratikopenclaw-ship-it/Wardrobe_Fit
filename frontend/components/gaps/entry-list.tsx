'use client';

// FORK: one editable list, for the essentials and for the stores.
import { useState, type ReactNode } from 'react';
import { ChevronDown, Loader2, Plus } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { toast } from 'sonner';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Switch } from '@/components/ui/switch';
import { useDeleteEntry, useSaveEntry } from '@/lib/hooks/use-gaps';

const NEW = 'new';

interface EntryListProps<F, T> {
  path: '/essentials' | '/stores';
  title: string;
  entries: T[];
  detail: (entry: T) => string;
  blank: F;
  fieldsOf: (entry: T) => F;
  isValid: (draft: F) => boolean;
  renderForm: (draft: F, set: (edits: Partial<F>) => void, id: string) => ReactNode;
}

export function EntryList<F, T extends { key: string; name: string; is_active: boolean }>({
  path, title, entries, detail, blank, fieldsOf, isValid, renderForm,
}: EntryListProps<F, T>) {
  const t = useTranslations('laundry.shopping');
  const ts = useTranslations('laundry.settings');
  const save = useSaveEntry<F>(path);
  const remove = useDeleteEntry(path);
  const [openKey, setOpenKey] = useState<string | null>(null);
  const [draft, setDraft] = useState<F>(blank);
  const onError = () => toast.error(ts('saveError'));

  const open = (key: string | null, fields: F = blank) => {
    setOpenKey(key);
    setDraft(fields);
  };
  const form = (key: string, name?: string) => (
    <div className="space-y-4 border-t p-4">
      {renderForm(draft, (edits) => setDraft((previous) => ({ ...previous, ...edits })), key)}
      <div className="flex justify-between gap-2">
        <Button
          disabled={!isValid(draft) || save.isPending}
          onClick={() =>
            save.mutate(
              { key: key === NEW ? undefined : key, edits: draft },
              {
                onSuccess: () => {
                  toast.success(ts('saved'));
                  open(null);
                },
                onError,
              },
            )
          }
        >
          {save.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
          {ts('save')}
        </Button>
        {name && (
          <AlertDialog>
            <AlertDialogTrigger asChild>
              <Button variant="ghost" className="text-destructive">{t('delete')}</Button>
            </AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>{t('deleteTitle', { name })}</AlertDialogTitle>
                <AlertDialogDescription>{t('deleteHint')}</AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>{t('cancel')}</AlertDialogCancel>
                <AlertDialogAction
                  onClick={() => remove.mutate(key, { onSuccess: () => open(null), onError })}
                >
                  {t('delete')}
                </AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        )}
      </div>
    </div>
  );

  return (
    <section aria-label={title} className="space-y-2">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">{title}</h2>
        <Button
          variant="outline"
          size="sm"
          aria-label={t('addTo', { list: title })}
          aria-expanded={openKey === NEW}
          onClick={() => open(openKey === NEW ? null : NEW)}
        >
          <Plus className="mr-1 h-4 w-4" />
          {t('add')}
        </Button>
      </div>
      {openKey === NEW && <Card>{form(NEW)}</Card>}
      {entries.map((entry) => {
        const isOpen = openKey === entry.key;
        return (
          <Card key={entry.key}>
            <div className="flex items-center gap-3 p-4">
              <button
                type="button"
                aria-expanded={isOpen}
                aria-label={t('edit', { name: entry.name })}
                className="flex min-w-0 flex-1 items-center gap-2 text-left"
                onClick={() => open(isOpen ? null : entry.key, fieldsOf(entry))}
              >
                <ChevronDown className={`h-4 w-4 shrink-0 transition-transform ${isOpen ? 'rotate-180' : ''}`} />
                <span className="min-w-0">
                  <span className="block truncate font-medium">{entry.name}</span>
                  <span className="block truncate text-xs text-muted-foreground">{detail(entry)}</span>
                </span>
              </button>
              <Switch
                aria-label={t('use', { name: entry.name })}
                checked={entry.is_active}
                disabled={save.isPending}
                onCheckedChange={(is_active) =>
                  save.mutate({ key: entry.key, edits: { is_active } }, { onError })
                }
              />
            </div>
            {isOpen && form(entry.key, entry.name)}
          </Card>
        );
      })}
    </section>
  );
}
