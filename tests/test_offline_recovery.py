"""Financial recovery tests: real process death before COMMIT and verified backups."""
from contextlib import closing
import json
import os
import sqlite3
import subprocess
import sys
import uuid

import pytest
from app.core import Store, Conflict
from scripts.backup_sqlite import copy_verified


@pytest.mark.parametrize('journal',['delete','wal'])
def test_backup_restore_preserves_ledger_and_receipt(tmp_path,journal):
    src=tmp_path/'source.sqlite3'
    store=Store(src)
    with closing(store.connect()) as c:
        assert c.execute('PRAGMA journal_mode='+journal).fetchone()[0]==journal
    p=store.add_product('Rice','unit',199,10,0)
    customer=store.add_customer('Buyer',10000)
    d=store.prepare({'customer_id':customer['id'],'cash_paise':100,
                     'items':[{'product_id':p['id'],'quantity':2}]})
    receipt=store.commit(d['draft_id'],True,d['confirmation_token'])
    store.movement('repayment',customer['id'],98,str(uuid.uuid4()),True)
    before=store.snapshot()
    totals=store.summary()
    copy=copy_verified(src,tmp_path/'backup.sqlite3')
    restored=Store(copy_verified(copy,tmp_path/'restored.sqlite3'))
    assert restored.snapshot()==before
    assert restored.summary()==totals
    assert restored.commit(d['draft_id'],True,d['confirmation_token'])==receipt
    assert restored.summary()==totals
    with pytest.raises(FileExistsError):
        copy_verified(src,copy)
    assert Store(copy).summary()==totals


def test_backup_rejects_mismatched_aggregates(tmp_path):
    store=Store(tmp_path/'source.sqlite3')
    with closing(store.connect()) as c,c:
        c.execute("UPDATE local_history_totals_v1 SET total_sales='999'")
    target=tmp_path/'invalid.sqlite3'
    with pytest.raises(ValueError,match='aggregates disagree'):
        copy_verified(store.path,target)
    assert not target.exists()


@pytest.mark.parametrize('journal',['delete','wal'])
def test_kill_mid_sale_rolls_back_everything(tmp_path,journal):
    path=tmp_path/'crash.sqlite3'
    store=Store(path)
    with closing(store.connect()) as c:
        assert c.execute('PRAGMA journal_mode='+journal).fetchone()[0]==journal
    p=store.add_product('Rice','unit',199,10,9)
    customer=store.add_customer('Buyer',10000)
    d=store.prepare({'customer_id':customer['id'],'cash_paise':0,
                     'items':[{'product_id':p['id'],'quantity':2}]})
    before=store.snapshot()
    totals=store.summary()
    code="""import json, os, sys
from app.core import Store
s=Store(sys.argv[1])
d=json.load(sys.stdin)
connect=s.connect
def instrument():
    c=connect()
    def trace(sql):
        # Inventory, customer and outbox statements have executed inside
        # BEGIN IMMEDIATE; exit before receipt insertion and COMMIT.
        if sql.lstrip().upper().startswith('INSERT INTO SALE '):
            os._exit(73)
    c.set_trace_callback(trace)
    return c
s.connect=instrument
s.commit(d['draft_id'],True,d['confirmation_token'])
"""
    child=subprocess.run([sys.executable,'-c',code,str(path)],input=json.dumps(d),
                         text=True,capture_output=True,timeout=20)
    assert child.returncode==73
    recovered=Store(path)
    assert recovered.snapshot()==before
    assert recovered.summary()==totals
    receipt=recovered.commit(d['draft_id'],True,d['confirmation_token'])
    assert receipt==recovered.commit(d['draft_id'],True,d['confirmation_token'])
    assert recovered.summary()['sale_count']==1
    assert recovered.summary()['outstanding']==398
    assert recovered.read('products',p['id'])['stock']==8
