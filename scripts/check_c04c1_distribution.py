"""Verify dated movement rules and existing independent modules in the wheel."""

from check_c03b_distribution import CASES, main


CASES['dated_segment_without_seconds_or_domains'] = '''
from fractions import Fraction
from noyau.contracts import StableId
from noyau.values import Unit
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.locomotion import DurationRule,MovePlan,plan_move
s=lambda name:StableId('wheel',name)
clock=Clock(s('clock'),s('epoch'))
unit=Unit(s('m'),s('length'))
origin=Point(s('frame'),(0,0),unit);destination=Point(s('frame'),(6,4),unit)
plan=plan_move(origin,destination,clock.instant(5),DurationRule(clock.duration(4)))
assert plan.finish.ticks==9
assert plan.sample(clock.instant(4)).position is origin
assert plan.sample(clock.instant(7)).position.coordinates==(3,2)
assert plan.sample(clock.instant(100)).position is destination
assert MovePlan.from_wire(plan.to_wire())==plan
loaded=sorted(n for n in sys.modules if n.startswith('noyau.'))
assert loaded==['noyau._wire','noyau.codec','noyau.contracts','noyau.locomotion','noyau.spatial','noyau.temporal','noyau.values'],loaded
assert 'tkinter' not in sys.modules
print(json.dumps({'loaded_modules':loaded,'unscaled_clock_supported':True,'exact_analytic_midpoint':True,'plan_roundtrip':True}))
'''

CASES['maximum_speed_and_exact_arrival'] = '''
from fractions import Fraction
from noyau.contracts import StableId,ContractError,INT64_MAX
from noyau.values import Unit
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.locomotion import DurationRule,SpeedRule,plan_move
s=lambda name:StableId('wheel',name)
clock=Clock(s('clock'),s('epoch'),Fraction(1,120));unit=Unit(s('m'),s('length'))
origin=Point(s('frame'),(0,0),unit);destination=Point(s('frame'),(3,4),unit)
plan=plan_move(origin,destination,clock.instant(10),SpeedRule(clock,2))
assert plan.duration.ticks==300 and plan.finish.ticks==310
assert plan.sample(clock.instant(160)).position.coordinates==(Fraction(3,2),2)
assert plan.sample(clock.instant(310)).position is destination
diagonal=plan_move(origin,Point(s('frame'),(1,1),unit),clock.instant(0),SpeedRule(clock,1))
assert diagonal.duration.ticks==170
assert Fraction(169,120)**2<2<=Fraction(170,120)**2
tiny=Point(s('frame'),(Fraction(1,INT64_MAX),0),unit)
exact=plan_move(origin,tiny,clock.instant(0),DurationRule(clock.duration(2)))
try: exact.sample(clock.instant(1))
except ContractError as error: assert error.code=='unrepresentable_position'
else: raise AssertionError('unrepresentable position must not be rounded')
assert exact.sample(clock.instant(2)).position is tiny
print(json.dumps({'speed_units':'coordinate units per second','five_units_at_two_per_second_ticks':300,'diagonal_arrival_ticks':170,'nonportable_interior_refused':True,'no_position_published':True}))
'''


if __name__ == '__main__':
    main()
