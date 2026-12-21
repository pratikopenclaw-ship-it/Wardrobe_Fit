# FORK (spec §1): pg_dump of the same major version as the database, rsync and cron.
FROM postgres:15-alpine
RUN apk add --no-cache bash rsync
COPY crontab /etc/crontabs/root
CMD ["crond", "-f", "-l", "6"]
