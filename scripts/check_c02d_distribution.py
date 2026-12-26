"""Check the C02d wheel from an empty directory with isolated Python imports."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


CASES = {
    "independent_interactions": '''
import noyau
from noyau.occupancy import Bounds, Occupant, OccupancyIndex
from noyau.interactions import Capability, InteractionProfile, InteractionWorld
assert noyau.__version__ == "0.1.0a11"
index = OccupancyIndex(Bounds((-10,-10,-10),(10,10,10)))
index = index.with_occupant(Occupant("a",(Bounds.from_size((1,1,1)),)))
index = index.with_occupant(Occupant("b",(Bounds.from_size((1,1,1),at=(2,0,0)),)))
world = InteractionWorld(index, {"a":InteractionProfile(can_penetrate=True),
                               "b":InteractionProfile(penetrate=Capability(True,2))})
refused=world.prepare_translation("a",(2,0,0),mode="penetrate",effort=1)
assert not refused.accepted and refused.result is None
accepted=world.prepare_translation("a",(2,0,0),mode="penetrate",effort=2)
assert accepted.accepted
assert len(world.commit(accepted).index)==2 and world.index.get("a").parts[0].lower==(0,0,0)
loaded=sorted(name for name in sys.modules if name.startswith("noyau."))
assert loaded==["noyau.interactions","noyau.motion","noyau.occupancy"],loaded
print(json.dumps({"loaded_modules":loaded,"retained_identities":2,"refusal_preserves_source":True}))
''',
    "optional_graphic_adapter": '''
from noyau.graphics import Scene
from noyau.graphics_placement import GraphicPlacement
from noyau.graphics_interactions import GraphicInteractions
from noyau.interactions import Capability, InteractionProfile
from noyau.occupancy import Bounds, OccupancyIndex
scene=Scene(); scene.place("block",id="a"); scene.place("block",at=(1,0,0),id="b")
placement=GraphicPlacement(scene,OccupancyIndex(Bounds((-10,-10,-10),(10,10,10))))
controller=GraphicInteractions(placement, {"a":InteractionProfile(can_displace=True),
                                         "b":InteractionProfile(displace=Capability(True,2))})
before=scene.instances(); revision=scene.revision
plan=controller.prepare_translation("a",(1,0,0),mode="displace",effort=2)
assert plan.accepted and scene.instances()==before
controller.commit(plan)
assert scene.get("a").at==(1,0,0) and scene.get("b").at==(2,0,0)
assert scene.revision==revision+1 and controller.world.index is placement.index
loaded=sorted(name for name in sys.modules if name.startswith("noyau."))
assert loaded==["noyau.graphics","noyau.graphics_interactions","noyau.graphics_placement",
                "noyau.interactions","noyau.motion","noyau.occupancy"],loaded
assert "tkinter" not in sys.modules
print(json.dumps({"loaded_modules":loaded,"single_scene_revision":True,"two_objects_published":True}))
''',
    "svg_without_interactions": '''
from pathlib import Path
from noyau.graphics_tk import main
assert main(["--svg","scene.svg"])==0
assert Path("scene.svg").read_text().lstrip().startswith("<svg")
loaded=sorted(name for name in sys.modules if name.startswith("noyau."))
assert loaded==["noyau.graphics","noyau.graphics_tk","noyau.graphics_view"],loaded
assert "tkinter" not in sys.modules
print(json.dumps({"loaded_modules":loaded,"svg_generated":True,"tkinter_loaded":False}))
''',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    wheel = args.wheel.resolve(strict=True)
    results = []
    for name, body in CASES.items():
        code = "import json,sys\nsys.path.insert(0," + repr(str(wheel)) + ")\n" + body
        with tempfile.TemporaryDirectory(prefix="c02d-isolated-") as temporary:
            run = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", code],
                                 cwd=temporary, text=True, capture_output=True, check=False)
        if run.returncode:
            raise SystemExit(f"{name} failed ({run.returncode})\n{run.stdout}\n{run.stderr}")
        result = json.loads(run.stdout.strip().splitlines()[-1])
        results.append({"case": name, "exit_code": run.returncode, "isolated": True,
                        "no_site": True, **result})
    receipt = {"wheel": wheel.name, "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
               "size_bytes": wheel.stat().st_size, "runtime_dependencies": [],
               "build_command": "python3 -m pip wheel . --no-deps --no-build-isolation --no-index --wheel-dir dist",
               "verification_command": "python3 -B -S scripts/check_c02d_distribution.py dist/" + wheel.name,
               "cases": results}
    encoded = json.dumps(receipt, ensure_ascii=False, indent=2) + "\n"
    if args.output is not None:
        args.output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")


if __name__ == "__main__":
    main()
