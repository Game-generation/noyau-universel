"""Check C03b and previous autonomous capabilities from the built wheel only."""

from check_c05_distribution import CASES, main


CASES['information_without_relations_or_space'] = '''
from noyau.contracts import StableId,Origin
from noyau.temporal import Clock
from noyau.information import Assertion,Notice
s=lambda name:StableId('wheel',name)
clock=Clock(s('clock'),s('epoch'))
origin=Origin('initial',s('source'),s('configuration'))
claim=Assertion(s('claim'),s('subject'),s('kind'),s('context'),{'reading':True},clock.instant(2),origin)
notice=Notice(s('notice'),claim,s('sender'),s('receiver'),clock.instant(5),clock.instant(12),origin)
assert Notice.from_wire(notice.to_wire())==notice
loaded=sorted(n for n in sys.modules if n.startswith('noyau.'))
assert loaded==['noyau._wire','noyau.codec','noyau.commands','noyau.contracts','noyau.information','noyau.temporal'],loaded
print(json.dumps({'loaded_modules':loaded,'three_dates':[2,5,12],'runtime_dependencies':[]}))
'''

CASES['delayed_notice_resume_and_duplicate'] = '''
from noyau.contracts import StableId,Origin
from noyau.temporal import Clock,EventQueue
from noyau.commands import CommandOwner
from noyau.information import Assertion,Notice,make_inbox_model,inbox_state
from noyau.information_delivery import NoticeDelivery
s=lambda name:StableId('wheel',name)
clock=Clock(s('clock'),s('epoch'));origin=Origin('initial',s('source'),s('setup'))
model=make_inbox_model()
owner=CommandOwner(s('owner'),model,inbox_state(s('receiver'),clock.id),origin)
stream=NoticeDelivery(s('stream'),EventQueue(s('queue'),clock),owner)
claim=Assertion(s('claim'),s('subject'),s('kind'),s('context'),{'value':3},clock.instant(2),origin)
notice=Notice(s('notice'),claim,s('sender'),s('receiver'),clock.instant(5),clock.instant(12),origin)
stream.schedule(notice)
stream=NoticeDelivery.from_state(stream.export_state(),model)
assert stream.received()==() and stream.deliver_next(clock.instant(11)) is None
receipt=stream.deliver_next(clock.instant(30))
assert stream.now.ticks==12 and receipt.result['received_at']['ticks']=='12'
stream=NoticeDelivery.from_state(stream.export_state(),model)
before=stream.export_state();stream.schedule(notice)
assert stream.export_state()==before and stream.receipt(notice.id)==receipt
assert stream.deliver_next(clock.instant(30)) is None
loaded=sorted(n for n in sys.modules if n.startswith('noyau.'))
assert not any(n in loaded for n in ['noyau.relations','noyau.graphics','noyau.mechanics','noyau.occupancy'])
assert 'tkinter' not in sys.modules
print(json.dumps({'loaded_modules':loaded,'resumed_in_transit':True,'received_without_early_revelation':True,'duplicate_without_effect':True}))
'''

CASES['optional_relation_effect_on_reception'] = '''
from fractions import Fraction
from noyau.contracts import StableId,Origin
from noyau.temporal import Clock,EventQueue
from noyau.commands import CommandOwner
from noyau.information import Assertion,Notice,make_inbox_model,inbox_state
from noyau.information_delivery import NoticeDelivery
from noyau.information_relations import relation_delta_rule
from noyau.relations import ScalarScale,RelationValue,RelationLink,RelationIndex
s=lambda name:StableId('wheel',name)
clock=Clock(s('clock'),s('epoch'));origin=Origin('initial',s('source'),s('setup'))
scale=ScalarScale(s('dimension'),1,Fraction(0),Fraction(10))
index=RelationIndex(s('relations'),(RelationLink(s('link'),s('receiver'),s('subject'),s('kind'),s('context'),(RelationValue(scale,Fraction(2)),)),))
rule=relation_delta_rule(s('rule'),1,assertion_kind=s('report'),context=s('context'),link_id=s('link'),scale=scale,delta=Fraction(3))
model=make_inbox_model(rule)
owner=CommandOwner(s('owner'),model,inbox_state(s('receiver'),clock.id,data=index.to_wire(),rule=rule),origin)
stream=NoticeDelivery(s('stream'),EventQueue(s('queue'),clock),owner)
claim=Assertion(s('claim'),s('subject'),s('report'),s('context'),None,clock.instant(0),origin)
notice=Notice(s('notice'),claim,s('sender'),s('receiver'),clock.instant(1),clock.instant(2),origin)
stream.schedule(notice);stream.deliver_next(clock.instant(2))
restored=NoticeDelivery.from_state(stream.export_state(),model)
assert RelationIndex.from_wire(restored.query_state()['data']).read_dimension(s('link'),scale.id).value==5
assert restored.receipt(notice.id).result['effect']['status']=='accepted'
loaded=sorted(n for n in sys.modules if n.startswith('noyau.'))
assert 'noyau.information_relations' in loaded and 'noyau.relations' in loaded
assert not any(n.startswith('noyau.graphics') or n.startswith('noyau.mechanics') for n in loaded)
print(json.dumps({'loaded_modules':loaded,'exact_relation_after':'5','receipt_and_effect_recovered':True}))
'''

CASES['static_relations_without_information'] = '''
from fractions import Fraction
from noyau.contracts import StableId
from noyau.relations import ScalarScale,RelationValue,RelationLink,RelationIndex
s=lambda name:StableId('wheel',name)
scale=ScalarScale(s('scale'),1,Fraction(-1),Fraction(1))
index=RelationIndex(s('index'),(RelationLink(s('link'),s('a'),s('b'),s('kind'),s('context'),(RelationValue(scale,None),)),))
assert index.read_dimension(s('link'),scale.id).status=='unknown'
loaded=sorted(n for n in sys.modules if n.startswith('noyau.'))
assert loaded==['noyau.codec','noyau.contracts','noyau.relations','noyau.values'],loaded
print(json.dumps({'loaded_modules':loaded,'static_relation_independence_preserved':True}))
'''


if __name__ == '__main__':
    main()
