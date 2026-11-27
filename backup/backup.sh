#!/bin/sh
# pipefail : sans lui, un échec de pg_dump est masqué par gzip (qui réussit) et laisse un dump vide de 20 octets
set -eo pipefail

FILENAME="/backups/botox_$(date -u +%Y-%m-%d).sql.gz"
TMP_FILE="$FILENAME.tmp"

echo "[$(date -u)] Starting backup → $FILENAME"
# Écrit dans un fichier temporaire, renommé seulement si le dump a réussi : jamais de fichier vide ou partiel
if ! pg_dump -h db -U "$POSTGRES_USER" "$POSTGRES_DB" | gzip > "$TMP_FILE"; then
    rm -f "$TMP_FILE"
    echo "[$(date -u)] Backup FAILED (pg_dump error above), no file written" >&2
    exit 1
fi
mv "$TMP_FILE" "$FILENAME"
echo "[$(date -u)] Backup done ($(du -h "$FILENAME" | cut -f1))"

# Remove dumps older than 90 days (~13 weekly backups)
find /backups -name "botox_*.sql.gz" -mtime +90 -delete
