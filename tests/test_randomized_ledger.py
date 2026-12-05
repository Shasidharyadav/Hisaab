"""Seeded model-based tests compare SQLite against an independent integer ledger."""
from decimal import Decimal, ROUND_HALF_UP
import random
import uuid
import pytest
from app.core import Store, Conflict
from app.local_totals import history_totals
from contextlib import closing


@pytest.mark.parametrize('seed',[17,271,20261206,99991])
def test_randomized_financial_operations(tmp_path,seed):
    rng=random.Random(seed)
    s=Store(tmp_path/'random.sqlite3')
    p=s.add_product('Rice','g',1379,3000,50)
    c=s.add_customer('Buyer',10000)
    stock, balance=3000,0
    count=total=cash_sum=credit_sum=repaid=0
    for step in range(250):
        operation=rng.choice(('sale','sale','restock','repayment','cancel'))
        if operation=='restock':
            quantity=rng.randint(1,1000)
            rid=str(uuid.uuid4())
            receipt=s.movement('restock',p['id'],quantity,rid,True)
            assert receipt==s.movement('restock',p['id'],quantity,rid,True)
            stock+=quantity
        elif operation=='repayment':
            amount=rng.randint(1,max(1,balance+100))
            rid=str(uuid.uuid4())
            if amount>balance:
                with pytest.raises(Conflict):
                    s.movement('repayment',c['id'],amount,rid,True)
            else:
                receipt=s.movement('repayment',c['id'],amount,rid,True)
                assert receipt==s.movement('repayment',c['id'],amount,rid,True)
                balance-=amount
                repaid+=amount
        else:
            quantity=rng.randint(1,1500)
            amount=int((Decimal(1379)*quantity/1000).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
            cash=rng.randint(0,amount)
            credit=amount-cash
            d=s.prepare({'customer_id':c['id'],'cash_paise':cash,
                         'items':[{'product_id':p['id'],'quantity':quantity}]})
            valid=quantity<=stock and balance+credit<=10000
            assert d['preview']['can_confirm']==valid
            assert d['preview']['total']==amount
            if operation=='cancel':
                s.cancel(d['draft_id'],d['confirmation_token'])
                with pytest.raises(Conflict):
                    s.commit(d['draft_id'],True,d['confirmation_token'])
            elif not valid:
                with pytest.raises(Conflict):
                    s.commit(d['draft_id'],True,d['confirmation_token'])
            else:
                with pytest.raises(Conflict):
                    s.commit(d['draft_id'],False,d['confirmation_token'])
                receipt=s.commit(d['draft_id'],True,d['confirmation_token'])
                assert receipt==s.commit(d['draft_id'],True,d['confirmation_token'])
                stock-=quantity
                balance+=credit
                count+=1;total+=amount;cash_sum+=cash;credit_sum+=credit
        assert s.read('products',p['id'])['stock']==stock
        assert s.read('customers',c['id'])['balance']==balance
        assert s.summary(include_low_stock=False)=={
            'sale_count':count,'total_sales':total,'cash_sales':cash_sum,
            'credit_sales':credit_sum,'repayments':repaid,'outstanding':balance}
        assert total==cash_sum+credit_sum and balance==credit_sum-repaid
        if step%25==0:
            with closing(s.connect()) as conn:
                assert history_totals(conn)=={k:v for k,v in s.summary(include_low_stock=False).items() if k!='outstanding'}
