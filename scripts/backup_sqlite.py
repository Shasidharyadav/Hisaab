"""Create and verify an offline SQLite backup; never overwrite an existing file."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3

from app import local_totals


def register(c):
    c.create_function('hisaab_casefold',1,str.casefold,deterministic=True)
    c.create_function('hisaab_add_int',3,local_totals.add_int,deterministic=True)


def verify(c):
    register(c)
    if c.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
        raise ValueError('SQLite integrity check failed.')
    if local_totals.history_totals(c)!=local_totals.read(c):
        raise ValueError('Stored history aggregates disagree with source records.')


def copy_verified(source, destination):
    """SQLite online backup provides a coherent copy, including committed WAL rows."""
    src=Path(source).resolve(strict=True)
    dest=Path(destination)
    if not src.is_file():
        raise ValueError('Source must be an existing SQLite file.')
    # Exclusive creation also protects against following destination symlinks.
    fd=os.open(dest,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    os.close(fd)
    try:
        with closing(sqlite3.connect(src.as_uri()+'?mode=ro',uri=True,timeout=10)) as old:
            register(old)
            with closing(sqlite3.connect(dest,timeout=10)) as new:
                register(new)
                old.backup(new,pages=256,sleep=.05)
                verify(new)
        # Flush backup file after verification. Never claim directory fsync or a power-loss guarantee.
        with dest.open('rb') as handle:
            os.fsync(handle.fileno())
        return dest
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('destination',type=Path)
    a=p.parse_args()
    copy_verified(a.source,a.destination)
    print('Verified SQLite copy created. Keep it private; it contains shop records and local approval tokens.')


if __name__=='__main__':
    main()
