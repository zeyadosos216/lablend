# LabLend backup sidecar: pg_dump of the database, uploaded to S3 with the
# EC2 instance role (no keys). Same PostgreSQL major version as the database,
# so pg_dump/pg_restore always match the server.
FROM postgres:16-alpine
RUN apk add --no-cache aws-cli
COPY --chmod=755 backup.sh /usr/local/bin/backup.sh
USER postgres
ENTRYPOINT ["/usr/local/bin/backup.sh"]
CMD ["loop"]
