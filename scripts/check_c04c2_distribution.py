"""Verify supplied routes, optional export and existing independent wheel APIs."""

from check_c04c1_distribution import CASES, main


CASES['supplied_route_with_corner_and_wait'] = '''
from fractions import Fraction
from noyau.contracts import StableId
from noyau.values import Unit
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.locomotion import DurationRule
from noyau.routes import MoveTo,WaitFor,plan_route
s=lambda name:StableId('wheel',name)
clock=Clock(s('clock'),s('epoch'));unit=Unit(s('m'),s('length'))
point=lambda x,y:Point(s('frame'),(x,y),unit)
origin=point(0,0);corner=point(4,0);destination=point(4,6)
route=plan_route(origin,[MoveTo(corner),WaitFor(clock.duration(2)),
                       MoveTo(destination,DurationRule(clock.duration(6)))],
                 clock.instant(10),DurationRule(clock.duration(4)))
assert route.finish.ticks==22 and route.duration.ticks==12
assert route.sample(clock.instant(9)).status=='pending'
assert route.sample(clock.instant(12)).position.coordinates==(2,0)
assert route.sample(clock.instant(14)).status=='waiting'
assert route.sample(clock.instant(15)).position is corner
assert route.sample(clock.instant(16)).step_index==2
assert route.sample(clock.instant(19)).position.coordinates==(4,3)
assert route.sample(clock.instant(22)).position is destination
assert route.sample(clock.instant(22)).status=='arrived'
loaded=sorted(n for n in sys.modules if n.startswith('noyau.'))
assert loaded==['noyau._wire','noyau.codec','noyau.contracts','noyau.locomotion',
                'noyau.routes','noyau.spatial','noyau.temporal','noyau.values'],loaded
print(json.dumps({'loaded_modules':loaded,'corner_preserved':True,'wait_immobile':True,
                  'no_state_owner_or_renderer':True,'finish_ticks':22}))
'''

CASES['route_definition_export_rebuilds_derived_data'] = '''
from fractions import Fraction
from noyau import codec
from noyau.contracts import StableId
from noyau.values import Unit
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.locomotion import SpeedRule
from noyau.routes import MoveTo,WaitFor,RoutePlan,plan_route
s=lambda name:StableId('wheel',name)
clock=Clock(s('clock'),s('epoch'),Fraction(1,2));unit=Unit(s('m'),s('length'))
p=lambda x,y:Point(s('frame'),(x,y),unit)
route=plan_route(p(0,0),[MoveTo(p(3,4)),WaitFor(clock.duration(3)),MoveTo(p(6,4))],
                 clock.instant(7),SpeedRule(clock,2))
wire=route.to_wire()
assert set(wire)=={'schema','version','origin','start','rule','steps'}
assert wire['schema']=='noyau.route_plan' and wire['version']==1
restored=RoutePlan.from_wire(codec.loads(codec.dumps(wire)))
assert restored==route and restored.finish.ticks==18
before=codec.dumps(restored.to_wire())
for tick in (18,7,17,6,12,16,15,8,11,14,9,10,13,100):
    assert restored.sample(clock.instant(tick))==route.sample(clock.instant(tick))
assert codec.dumps(restored.to_wire())==before
assert restored.segments is not route.segments
assert 'noyau.commands' not in sys.modules and 'noyau.information' not in sys.modules
print(json.dumps({'input_definition_only':True,'derived_segments_rebuilt':True,
                  'query_order_neutral':True,'finish_ticks':18}))
'''

CASES['temporary_route_and_export_budget_are_separate'] = '''
from unittest.mock import patch
from noyau import codec
from noyau.contracts import StableId,ContractError
from noyau.values import Unit
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.locomotion import DurationRule
from noyau.routes import MoveTo,WaitFor,RoutePlan,plan_route
s=lambda name:StableId('wheel',name)
clock=Clock(s('clock'),s('epoch'));unit=Unit(s('m'),s('length'))
origin=Point(s('frame'),(0,0),unit);destination=Point(s('frame'),(2,0),unit)
steps=[MoveTo(destination),WaitFor(clock.duration(2))]
with patch.object(RoutePlan,'to_wire',side_effect=AssertionError('unexpected global export')):
    route=plan_route(origin,steps,clock.instant(0),DurationRule(clock.duration(2)))
    assert route.sample(clock.instant(1)).position.coordinates==(1,0)
try: plan_route(origin,steps,clock.instant(0),DurationRule(clock.duration(2)),max_steps=1)
except ContractError as error: assert error.code=='route_budget_exceeded'
else: raise AssertionError('budget exhaustion must not become an arrived prefix')
before=route.sample(clock.instant(1))
with patch.object(codec,'MAX_BYTES',64):
    try: route.to_wire()
    except ContractError as error: assert error.code=='json_size'
    else: raise AssertionError('oversized explicit export must fail')
    assert route.sample(clock.instant(1))==before
assert route.sample(clock.instant(4)).status=='arrived'
print(json.dumps({'runtime_without_global_export':True,'budget_refusal_without_prefix':True,
                  'export_refusal_preserves_runtime':True,'no_history_required':True}))
'''


if __name__ == '__main__':
    main()
