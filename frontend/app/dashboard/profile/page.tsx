'use client';

// FORK: the body profile (spec §6).
import { Loader2 } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { MeasurementsCard } from '@/components/body-profile/measurements-card';
import { PhotosCard } from '@/components/body-profile/photos-card';
import { ProfileCard } from '@/components/body-profile/profile-card';
import { SettingsHeader } from '@/components/laundry/settings-header';
import { useBodyProfile } from '@/lib/hooks/use-body-profile';

export default function BodyProfilePage() {
  const t = useTranslations('laundry.profile');
  const { data: profile, isLoading, isError } = useBodyProfile();

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <SettingsHeader title={t('title')} description={t('description')} />
      {isLoading && <Loader2 className="mx-auto h-6 w-6 animate-spin" />}
      {isError && !profile && (
        <Alert variant="destructive">
          <AlertDescription>{t('loadError')}</AlertDescription>
        </Alert>
      )}
      {profile && (
        <>
          <MeasurementsCard profile={profile} />
          <PhotosCard profile={profile} />
          {/* A new draft, or a confirmed one, starts the form afresh. */}
          <ProfileCard key={JSON.stringify(profile.draft ?? profile.values)} profile={profile} />
        </>
      )}
    </div>
  );
}
