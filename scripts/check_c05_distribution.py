"""Check independent exact stocks along with the existing optional C04 wheel cases."""
from check_c04_distribution import CASES, main

CASES['independent_stocks'] = '''
from noyau.stocks import ResourceKind, StockBin, StockBook, Transfer, MAX_QUANTITY
book=StockBook([ResourceKind('r','unit')],[StockBin('a','r',10,10),StockBin('b','r',0,4),StockBin('c','r',0,10)])
refused=book.prepare_transfers([Transfer('a','c',5),Transfer('a','b',5)])
assert not refused.accepted and refused.failed_at==1 and refused.result is None
assert book.bin('a').quantity==10
plan=book.prepare_transfers([Transfer('a','b',4),Transfer('a','c',6)])
result=book.commit(plan)
assert (result.bin('a').quantity,result.bin('b').quantity,result.bin('c').quantity)==(0,4,6)
assert result.total('r')==book.total('r')==10
large=StockBook([ResourceKind('r','unit')],[StockBin('a','r',MAX_QUANTITY,MAX_QUANTITY),StockBin('b','r',MAX_QUANTITY,MAX_QUANTITY)])
assert large.total('r')==2*MAX_QUANTITY
loaded=sorted(n for n in sys.modules if n.startswith('noyau.'))
assert loaded==['noyau.stocks'],loaded
assert 'tkinter' not in sys.modules and 'numpy' not in sys.modules
print(json.dumps({'loaded_modules':loaded,'late_refusal_preserves_source':True,'exact_conserved_total':True,'derived_total_beyond_int64':True}))
'''

if __name__ == '__main__':
    main()
