"""Whole mechanical steps publish geometry and velocity together."""
from dataclasses import replace
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from noyau.graphics import Scene, box_brick
from noyau.graphics_mechanics import GraphicMechanics, GraphicMechanicalPlan
from noyau.graphics_placement import GraphicPlacement, StalePlacementError
from noyau.graphics_view import RenderCache, Viewport
from noyau.interactions import InteractionProfile
from noyau.mechanics import BodyState, UniformAcceleration, Impulse
from noyau.mechanics_motion import SupportPlane
from noyau.occupancy import Bounds, OccupancyIndex, Occupant, OverlapPolicy


class GraphicMechanicsTests(unittest.TestCase):
    def controller(self, *, position=(0,0,1), velocity=(2,0,-4), support=True,
                   wall=False, index=None, scene=None, policy=OverlapPolicy()):
        if scene is None:
            scene=Scene();scene.place('block',at=position,id='body')
            if wall:
                scene.catalogue.define(box_brick('thin',(.1,2,2)))
                scene.place('thin',at=(1.25,0,0),id='wall')
        if index is None:
            index=OccupancyIndex(Bounds((-10,-10,-10),(10,10,10)))
        placement=GraphicPlacement(scene,index,policy=policy)
        return GraphicMechanics(placement,[BodyState('body',2,velocity)],
                                support=SupportPlane('plane',0) if support else None)

    def state(self, controller):
        return (controller.scene.instances(),controller.scene.revision,
                tuple(controller.scene._cache.items()),controller.scene._next_id,
                controller.placement._index,controller._world,controller._stamp)

    def unchanged(self, controller, state):
        self.assertEqual(self.state(controller),state)
        self.assertIs(controller.placement._index,state[4])
        self.assertIs(controller._world,state[5])

    def test_prepare_two_segments_then_publish_pose_index_velocity_once(self):
        c=self.controller();old=self.state(c)
        plan=c.prepare_step('body',.5,max_step=.5)
        self.assertTrue(plan.accepted)
        self.assertEqual([s.kind for s in plan.segments],['arrival','slide'])
        self.unchanged(c,old)
        result=c.commit(plan)
        self.assertIs(c.world,result)
        self.assertEqual(c.scene.revision,old[1]+1)
        self.assertEqual(c.scene.get('body').at,(1,0,0))
        self.assertEqual(c.body('body').velocity,(2,0,0))
        self.assertEqual(result.interactions.index.get('body').parts[0].lower,(1,0,0))
        self.assertEqual(plan.reaction.vector,(0,0,8))
        self.assertIs(c.placement.index,result.interactions.index)
        with self.assertRaises((ValueError,StalePlacementError)):
            c.commit(plan)

    def test_block_in_second_segment_does_not_publish_arrival_or_reaction(self):
        c=self.controller(wall=True);old=self.state(c)
        plan=c.step('body',.5,max_step=.5)
        self.assertFalse(plan.accepted)
        self.assertTrue(plan.segments[0].interaction.accepted)
        self.assertFalse(plan.segments[-1].interaction.accepted)
        self.assertIsNone(plan.reaction)
        self.assertEqual(plan.reason,'blocked_contact')
        self.unchanged(c,old)
        with self.assertRaisesRegex(ValueError,'refused_plan'):
            c.commit(plan)
        self.unchanged(c,old)

    def test_unknown_or_exhausted_budget_refuses_without_effect(self):
        c=self.controller(index=OccupancyIndex(Bounds((-10,-10,-10),(1.2,10,10))))
        old=self.state(c);plan=c.step('body',.5,max_step=.5)
        self.assertFalse(plan.accepted);self.assertEqual(plan.reason,'unknown_region')
        self.unchanged(c,old)
        c=self.controller(wall=True);old=self.state(c)
        plan=c.step('body',.5,max_step=.5,max_pair_tests=0)
        self.assertFalse(plan.accepted);self.assertEqual(plan.reason,'budget_exhausted')
        self.unchanged(c,old)

    def test_rest_reuses_geometry_then_zero_work_and_support_removal_wakes(self):
        c=self.controller(position=(0,0,0),velocity=(0,0,0))
        gravity=(UniformAcceleration('field',(0,0,-8)),)
        index,revision=c.placement.index,c.scene.revision
        first=c.step('body',.125,max_step=.125,accelerations=gravity)
        self.assertTrue(first.resting)
        self.assertEqual(first.reaction.vector,(0,0,2))
        self.assertIs(c.placement.index,index)
        self.assertEqual(c.scene.revision,revision)
        again=c.step('body',.125,max_step=.125,accelerations=gravity,max_pair_tests=0)
        self.assertEqual((again.pair_tests,again.segments),(0,()))
        self.assertTrue(c.set_support(None))
        falling=c.step('body',.125,max_step=.125,accelerations=gravity)
        self.assertTrue(falling.accepted)
        self.assertEqual(c.body('body').velocity,(0,0,-1))
        self.assertEqual(c.scene.get('body').at,(0,0,-.125))

    def test_same_pose_can_publish_velocity_without_a_scene_patch(self):
        c=self.controller(position=(0,0,0),velocity=(0,0,-4))
        index,revision=c.placement.index,c.scene.revision
        plan=c.prepare_step('body',.125,max_step=.125)
        self.assertIsNone(plan.placement_batch)
        c.commit(plan)
        self.assertEqual(c.body('body').velocity,(0,0,0))
        self.assertIs(c.placement.index,index)
        self.assertEqual(c.scene.revision,revision)

    def test_mass_velocity_support_and_profile_changes_invalidate_old_plan(self):
        for variant in ('body','support','profile'):
            with self.subTest(variant=variant):
                c=self.controller();plan=c.prepare_step('body',.5,max_step=.5)
                index=c.placement.index
                if variant=='body':c.set_body(BodyState('body',4,(2,0,-4)))
                elif variant=='support':c.set_support(None)
                else:c.set_profile('body',InteractionProfile(can_move=False))
                self.assertIs(c.placement.index,index)
                old=self.state(c)
                with self.assertRaisesRegex(ValueError,'stale_plan'):c.commit(plan)
                self.unchanged(c,old)

    def test_identical_settings_keep_plan_current(self):
        c=self.controller();plan=c.prepare_step('body',.5,max_step=.5)
        self.assertFalse(c.set_body(c.body('body')))
        self.assertFalse(c.set_support(c.world.support))
        self.assertFalse(c.set_profile('body',c.world.interactions.profile('body')))
        c.commit(plan)
        self.assertEqual(c.scene.get('body').at,(1,0,0))

    def test_external_pose_and_catalogue_changes_require_sync_and_expire_plans(self):
        for variant in ('pose','colour','visibility'):
            with self.subTest(variant=variant):
                c=self.controller();plan=c.prepare_step('body',.5,max_step=.5)
                if variant=='pose':c.scene.update('body',at=(0,1,1))
                elif variant=='visibility':c.scene.update('body',visible=False)
                else:
                    definition=c.scene.catalogue.get('block')
                    c.scene.catalogue.define(replace(definition,parts=tuple(replace(p,color='#112233') for p in definition.parts)))
                with self.assertRaises(StalePlacementError):c.commit(plan)
                self.assertTrue(c.synchronize())
                with self.assertRaises((ValueError,StalePlacementError)):c.commit(plan)
                self.assertEqual(c.body('body').mass,2)

    def test_external_deletion_requires_explicit_state_disposal(self):
        c=self.controller();body=c.body('body');c.placement.remove('body')
        with self.assertRaisesRegex(ValueError,'missing mechanical geometry'):c.synchronize()
        self.assertIs(c._world.body('body'),body)
        self.assertTrue(c.synchronize(drop_missing_bodies=True))
        self.assertEqual(dict(c.world.bodies),{})
        self.assertFalse(c.synchronize())
        with self.assertRaises(TypeError):c.synchronize(drop_missing_bodies=1)

    def test_detaching_dynamics_leaves_an_ordinary_object(self):
        c=self.controller();occupant=c.placement.index.get('body')
        c.remove_body('body')
        self.assertIs(c.placement.index.get('body'),occupant)
        self.assertEqual(c.scene.get('body').at,(0,0,1))
        self.assertTrue(c.set_body(BodyState('body',3)))
        self.assertEqual(c.body('body').mass,3)

    def test_disabled_movement_or_permissive_placement_policy_does_not_bypass_checks(self):
        c=self.controller(wall=True,policy=OverlapPolicy(allow_all=True))
        old=self.state(c);plan=c.step('body',.5,max_step=.5)
        self.assertEqual(plan.reason,'blocked_contact');self.unchanged(c,old)
        c.set_profile('body',InteractionProfile(can_move=False))
        old=self.state(c);plan=c.step('body',.5,max_step=.5)
        self.assertEqual(plan.reason,'movement_disabled');self.unchanged(c,old)

    def test_independent_hidden_obstacle_remains_outside_graphic_scene(self):
        index=OccupancyIndex(Bounds((-10,-10,-10),(10,10,10)))
        index=index.with_occupant(Occupant('hidden',(Bounds.from_size((.1,2,2),at=(1.25,0,0)),)))
        c=self.controller(index=index);old=self.state(c)
        plan=c.step('body',.5,max_step=.5)
        self.assertFalse(plan.accepted);self.unchanged(c,old)
        self.assertEqual([item.id for item in c.scene.instances()],['body'])
        with self.assertRaises(KeyError):c.set_body(BodyState('hidden',1))
        self.unchanged(c,old)

    def test_hidden_graphic_object_keeps_its_physics(self):
        c=self.controller();c.scene.update('body',visible=False);c.synchronize()
        plan=c.step('body',.5,max_step=.5)
        self.assertTrue(plan.accepted)
        self.assertFalse(c.scene.get('body').visible)
        self.assertEqual(c.scene.get('body').at,(1,0,0))

    def test_patch_prepare_or_commit_failure_preserves_every_owned_state(self):
        c=self.controller();old=self.state(c)
        with patch.object(GraphicPlacement,'prepare_batch',side_effect=ValueError('admission failed')):
            with self.assertRaisesRegex(ValueError,'admission failed'):c.prepare_step('body',.5,max_step=.5)
        self.unchanged(c,old)
        plan=c.prepare_step('body',.5,max_step=.5)
        with patch.object(Scene,'commit_patch',side_effect=ValueError('publication rejected')):
            with self.assertRaisesRegex(ValueError,'publication rejected'):c.commit(plan)
        self.unchanged(c,old)
        c.commit(plan)
        self.assertEqual(c.body('body').velocity,(2,0,0))

    def test_unrepresentable_graphic_pose_refuses_without_epsilon(self):
        scene=Scene();scene.place('block',at=(.2,0,0),id='body')
        c=self.controller(scene=scene,velocity=(1,0,0),support=False)
        old=self.state(c)
        with self.assertRaisesRegex(ValueError,'graphic_translation_unrepresentable'):
            c.prepare_step('body',.1,max_step=.1)
        self.unchanged(c,old)

    def test_camera_and_unchanged_projection_do_not_modify_or_wake_mechanics(self):
        c=self.controller(position=(0,0,0),velocity=(0,0,0))
        c.step('body',.125,max_step=.125,accelerations=(UniformAcceleration('field',(0,0,-8)),))
        old=self.state(c);cache=RenderCache();view=Viewport()
        cache.update(c.scene,view);unchanged=cache.update(c.scene,view)
        self.assertEqual(unchanged.projected_instances,0)
        cache.update(c.scene,replace(view,scale=view.scale*2))
        self.unchanged(c,old)

    def test_only_local_emitted_plan_and_valid_scene_bodies_are_admitted(self):
        c=self.controller();other=self.controller()
        plan=other.prepare_step('body',.5,max_step=.5);old=self.state(c)
        for bad in (object(),object.__new__(GraphicMechanicalPlan),plan):
            with self.assertRaises(ValueError):c.commit(bad)
        self.unchanged(c,old)
        with self.assertRaises(TypeError):GraphicMechanics(object())
        with self.assertRaises(TypeError):c.set_body(object())
        self.unchanged(c,old)

    def test_optional_adapter_imports_no_window_clock_or_external_package(self):
        code="import sys; import noyau.graphics_mechanics; assert 'tkinter' not in sys.modules; assert 'noyau.temporal' not in sys.modules; assert 'numpy' not in sys.modules"
        run=subprocess.run([sys.executable,'-S','-c',code],cwd=Path(__file__).resolve().parents[1],capture_output=True,text=True)
        self.assertEqual(run.returncode,0,run.stderr)


if __name__=='__main__':unittest.main()
