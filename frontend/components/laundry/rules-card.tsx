'use client';

// FORK: the way from upstream's settings page to ours.
import Link from 'next/link';
import { CalendarHeart, ChevronRight, Ruler, ShoppingBag, WashingMachine } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

export function RulesCard() {
  const t = useTranslations('laundry.settings');
  const links = [
    { href: '/dashboard/profile', label: t('profile'), icon: Ruler },
    { href: '/dashboard/settings/occasions', label: t('occasions'), icon: CalendarHeart },
    { href: '/dashboard/settings/washing', label: t('washing'), icon: WashingMachine },
    { href: '/dashboard/settings/shopping', label: t('shopping'), icon: ShoppingBag },
  ];
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('cardTitle')}</CardTitle>
        <CardDescription>{t('cardDescription')}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-2">
        {links.map(({ href, label, icon: Icon }) => (
          <Link
            key={href}
            href={href}
            className="flex items-center gap-3 rounded-md border p-3 text-sm font-medium hover:bg-muted"
          >
            <Icon className="h-4 w-4 text-muted-foreground" />
            <span className="flex-1">{label}</span>
            <ChevronRight className="h-4 w-4 text-muted-foreground" />
          </Link>
        ))}
      </CardContent>
    </Card>
  );
}
