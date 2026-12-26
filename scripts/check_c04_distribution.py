"""Verify C04 wheel imports and a minimal numerical use from an empty directory."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

CASES = {
    'independent_mechanics': '''
from noyau.mechanics import BodyState, Force, Impulse, UniformAcceleration, integrate
body=BodyState("whole-object", 4)
result=integrate(body, .125, forces=(Force("lift", (0,0,64)),),
                 accelerations=(UniformAcceleration("field", (0,0,-8)),),
                 impulses=(Impulse("initial",(4,0,0)),), max_step=.125)
assert result.after.velocity==(1,0,1) and result.delta==(.125,0,.125)
assert body.velocity==(0,0,0) and not hasattr(body,"position")
loaded=sorted(n for n in sys.modules if n.startswith("noyau."))
assert loaded==["noyau.mechanics"],loaded
assert "tkinter" not in sys.modules and "numpy" not in sys.modules
print(json.dumps({"loaded_modules":loaded,"no_position_owner":True,"explicit_sources":3}))
''',
    'legacy_interactions_without_mechanics': '''
from noyau.occupancy import Bounds, Occupant, OccupancyIndex
from noyau.interactions import InteractionWorld
index=OccupancyIndex(Bounds((-10,-10,-10),(10,10,10)))
index=index.with_occupant(Occupant("a",(Bounds.from_size((1,1,1)),)))
world=InteractionWorld(index)
plan=world.prepare_translation("a",(1,0,0))
assert plan.accepted and world.commit(plan).index.get("a").parts[0].lower==(1,0,0)
loaded=sorted(n for n in sys.modules if n.startswith("noyau."))
assert loaded==["noyau.interactions","noyau.motion","noyau.occupancy"],loaded
print(json.dumps({"loaded_modules":loaded,"legacy_independence":True}))
''',
    'svg_without_mechanics': '''
from pathlib import Path
from noyau.graphics_tk import main
assert main(["--svg","scene.svg"])==0
assert Path("scene.svg").read_text().lstrip().startswith("<svg")
loaded=sorted(n for n in sys.modules if n.startswith("noyau."))
assert loaded==["noyau.graphics","noyau.graphics_tk","noyau.graphics_view"],loaded
assert "tkinter" not in sys.modules
print(json.dumps({"loaded_modules":loaded,"svg_generated":True,"tkinter_loaded":False}))
''',
}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wheel',type=Path)
    parser.add_argument('--version',required=True)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args();wheel=args.wheel.resolve(strict=True)
    with zipfile.ZipFile(wheel) as package:
        metadata=[name for name in package.namelist() if name.endswith('.dist-info/METADATA')]
        assert len(metadata)==1
        info=package.read(metadata[0]).decode()
        assert f'Version: {args.version}\n' in info
        assert not any(line.startswith('Requires-Dist:') for line in info.splitlines())
    results=[]
    for name, body in CASES.items():
        code='import json,sys\nsys.path.insert(0,'+repr(str(wheel))+')\nimport noyau\nassert noyau.__version__=='+repr(args.version)+'\n'+body
        with tempfile.TemporaryDirectory(prefix='c04-isolated-') as temporary:
            run=subprocess.run([sys.executable,'-I','-S','-B','-c',code],cwd=temporary,
                               text=True,capture_output=True)
        if run.returncode:
            raise SystemExit(f'{name} failed ({run.returncode})\n{run.stdout}\n{run.stderr}')
        results.append({'case':name,'exit_code':0,'isolated':True,'no_site':True,
                        **json.loads(run.stdout.strip().splitlines()[-1])})
    receipt={'wheel':wheel.name,'version':args.version,'size_bytes':wheel.stat().st_size,
             'sha256':hashlib.sha256(wheel.read_bytes()).hexdigest(),'runtime_dependencies':[],
             'build_command':'python3 -m pip wheel . --no-deps --no-build-isolation --no-index --wheel-dir dist',
             'cases':results}
    encoded=json.dumps(receipt,ensure_ascii=False,indent=2)+'\n'
    if args.output:args.output.write_text(encoded)
    print(encoded,end='')


if __name__=='__main__':main()
