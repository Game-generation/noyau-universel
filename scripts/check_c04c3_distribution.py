"""Verify route execution and optional continuation from the isolated wheel."""

from check_c04c2_distribution import CASES, main


CASES['execution_pauses_waits_and_preserves_actual_arrival'] = '''
from noyau.contracts import StableId
from noyau.values import Unit
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.locomotion import DurationRule
from noyau.routes import MoveTo,WaitFor
from noyau.route_execution import RouteExecution
s=lambda name:StableId('wheel',name)
clock=Clock(s('clock'),s('epoch'));unit=Unit(s('m'),s('length'))
p=lambda x,y:Point(s('frame'),(x,y),unit)
execution=RouteExecution(clock,p(0,0))
execution.start([MoveTo(p(4,0)),WaitFor(clock.duration(2)),MoveTo(p(4,4))],
                DurationRule(clock.duration(4)))
route=execution.state.route
execution.advance(clock.instant(3))
assert execution.state.position.coordinates==(3,0)
execution.pause(at=clock.instant(5))
assert execution.state.mode=='paused' and execution.state.phase=='waiting'
assert execution.state.elapsed.ticks==5
execution.advance(clock.instant(20))
assert execution.state.elapsed.ticks==5 and execution.state.position.coordinates==(4,0)
execution.resume()
assert execution.state.route is route
execution.advance(clock.instant(26))
state=execution.state
assert state.mode=='arrived' and state.position.coordinates==(4,4)
assert state.now.ticks==26 and state.arrived_at.ticks==25
assert state.route is None and state.elapsed is None and state.progress==1
loaded=sorted(n for n in sys.modules if n.startswith('noyau.'))
assert 'noyau.route_execution_state' not in loaded
assert not any(n in loaded for n in ('noyau.commands','noyau.information','noyau.occupancy','noyau.graphics','noyau.mechanics'))
print(json.dumps({'paused_wait_preserved':True,'same_route_reused_on_resume':True,
                  'actual_arrival_ticks':25,'observed_now_ticks':26,'route_released_on_arrival':True,
                  'loaded_modules':loaded}))
'''

CASES['execution_replacement_and_local_plan_guards'] = '''
from noyau.contracts import StableId,ContractError
from noyau.values import Unit
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.locomotion import DurationRule
from noyau.routes import MoveTo
from noyau.route_execution import RouteExecution
s=lambda name:StableId('wheel',name)
clock=Clock(s('clock'),s('epoch'));unit=Unit(s('m'),s('length'))
p=lambda x,y:Point(s('frame'),(x,y),unit)
execution=RouteExecution(clock,p(0,0))
execution.start([MoveTo(p(10,0))],DurationRule(clock.duration(10)))
stale=execution.prepare_advance(clock.instant(8))
replacement=execution.prepare_replace([MoveTo(p(5,5))],DurationRule(clock.duration(4)),at=clock.instant(5))
assert execution.state.now.ticks==0
execution.commit(replacement);state=execution.state
assert state.position.coordinates==(5,0) and state.now.ticks==5
assert state.route.origin==p(5,0) and state.route.start==clock.instant(5)
assert execution.commit(replacement) is state and execution.state is state
try: execution.commit(stale)
except ContractError as error: assert error.code=='stale_plan'
else: raise AssertionError('old proposal must be refused')
foreign=RouteExecution(clock,state.position,now=state.now)
try: foreign.commit(replacement)
except ContractError as error: assert error.code=='foreign_plan'
else: raise AssertionError('equal data do not authorize a foreign proposal')
wrong=Point(s('other-frame'),(1,1),unit)
try: execution.replace([MoveTo(wrong)],DurationRule(clock.duration(2)),at=clock.instant(7))
except ContractError as error: assert error.code=='frame_mismatch'
else: raise AssertionError('bad replacement must be refused')
assert execution.state is state
try: execution.advance(clock.instant(7),expected_revision=state.revision-1)
except ContractError as error: assert error.code=='revision_conflict'
else: raise AssertionError('old decision must be refused')
assert execution.state is state
print(json.dumps({'replacement_uses_reached_position':True,'duplicate_local_commit_neutral':True,
                  'stale_and_foreign_refused':True,'late_failure_preserves_entire_state':True}))
'''

CASES['optional_execution_checkpoint_and_new_instance'] = '''
from unittest.mock import patch
from noyau import codec
from noyau.contracts import StableId,ContractError
from noyau.values import Unit
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.locomotion import DurationRule
from noyau.routes import MoveTo
from noyau.route_execution import RouteExecution
from noyau.route_execution_state import export_execution,restore_execution
s=lambda name:StableId('wheel',name)
clock=Clock(s('clock'),s('epoch'));unit=Unit(s('m'),s('length'))
p=lambda x,y:Point(s('frame'),(x,y),unit)
execution=RouteExecution(clock,p(0,0))
execution.start([MoveTo(p(10,0))],DurationRule(clock.duration(10)))
execution.pause(at=clock.instant(4))
old_plan=execution.prepare_resume(at=clock.instant(20))
wire=export_execution(execution)
assert set(wire)=={'schema','version','clock','now','revision','mode','position','route','elapsed','arrived_at'}
restored=restore_execution(codec.loads(codec.dumps(wire)))
assert restored.state==execution.state and restored.state is not execution.state
assert restored.state.route is not execution.state.route
try: restored.commit(old_plan)
except ContractError as error: assert error.code=='foreign_plan'
else: raise AssertionError('restoration creates a new local execution instance')
before=restored.state
with patch.object(codec,'MAX_BYTES',64):
    try: export_execution(restored)
    except ContractError as error: assert error.code=='json_size'
    else: raise AssertionError('export budget must be respected')
    assert restored.state is before
    restored.resume(at=clock.instant(20))
    restored.advance(clock.instant(26))
execution.resume(at=clock.instant(20));execution.advance(clock.instant(26))
assert restored.state==execution.state
assert restored.state.mode=='arrived' and restored.state.arrived_at.ticks==26
print(json.dumps({'paused_continuation_equivalent':True,'derived_route_rebuilt':True,
                  'old_plan_foreign_after_restore':True,'export_refusal_does_not_stop_execution':True}))
'''

CASES['temporary_execution_without_history_or_storage'] = '''
from unittest.mock import patch
from noyau import codec
from noyau.contracts import StableId
from noyau.values import Unit
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.locomotion import DurationRule
from noyau.routes import MoveTo
from noyau.route_execution import RouteExecution
s=lambda name:StableId('wheel',name)
clock=Clock(s('clock'),s('epoch'));unit=Unit(s('m'),s('length'))
p=lambda x,y:Point(s('frame'),(x,y),unit)
execution=RouteExecution(clock,p(0,0))
execution.start([MoveTo(p(20,0))],DurationRule(clock.duration(20)))
with patch.object(codec,'dumps',side_effect=AssertionError('unexpected runtime export')):
    before=execution.state
    assert execution.state is before
    proposal=execution.prepare_advance(clock.instant(2))
    assert execution.state is before
    execution.commit(proposal)
    execution.pause(at=clock.instant(3))
    execution.advance(clock.instant(10))
    execution.resume()
    execution.stop(at=clock.instant(12))
assert execution.state.mode=='stopped'
assert execution.state.position.coordinates==(5,0)
assert execution.state.route is None and execution.state.elapsed is None
fresh=RouteExecution(clock,execution.state.position,now=execution.state.now)
assert fresh.state.mode=='idle' and fresh.state.route is None
assert fresh.state.position==execution.state.position
assert 'noyau.route_execution_state' not in sys.modules
print(json.dumps({'passive_reads_and_preparations':True,'runtime_without_encoding':True,
                  'stopped_route_released':True,'position_only_restart_idle':True}))
'''


if __name__ == '__main__':
    main()
