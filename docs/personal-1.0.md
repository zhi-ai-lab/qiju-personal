# Qiju Personal 1.0.0

Qiju keeps one local memory directory for the agents running under your
account. You can continue using 0.7 JSONL records, Parquet archives and
project names in place. A local installation works without Git.

## Finding a handoff

Within one memory directory, automatic record numbers continue across
projects in the same session. Existing IDs stay unchanged. If a historical
ID belongs to more than one project, choose the project shown in search.

```sh
qiju search --scope all --session '<uuid>' --ids-only
qiju show '<uuid>:1' --project my-project
```

Use the same project with `qiju review lesson --project my-project` when
submitting evidence. Multiple versions within a single project remain
visible in search. An ambiguous lookup stops without choosing a version.

## Moving your memory

Run `qiju backup --local` for a file snapshot, or configure a dedicated
Git destination with `qiju setup`. For a move, restore to a new directory
and check the records there before selecting it as your `QIJU_HOME`.
Format 2 snapshots restore long-term JSONL and monthly Parquet archives
in their original locations. Older format 1 snapshots restore to JSONL.
The two copies evolve independently. Follow the
[backup and recovery instructions](cli-reference.md#memory-and-recovery)
for selecting a commit, protecting backups and checking a restore.

## Limits

Number allocation checks the local JSONL files and archived IDs under
the write lock. Corrupt data in another project can prevent a new log.
Explicit IDs and records created in independent copies may overlap.
Local snapshots and bare Git repositories contain plaintext. Keep older
snapshots protected even after redacting the current copy. Hosted Git
requires the encryption extra, a private repository and the original passphrase.

Two Apple silicon Macs restored matching records in a private GitHub
round trip. One used native SSH and the other used a test-only HTTPS
connection. Qiju uses SSH for hosted transfers. Simultaneous SSH on
both Macs, live Bitbucket transfers, signing, notarization and the full
platform matrix remain unverified.
