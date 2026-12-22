"""Deck transport for a dedicated, offline Training Mode sampling session."""
import io
import json
import re
import shlex
import subprocess
import time
import uuid
from pathlib import Path, PurePosixPath

from .archive_io import save
from .cpu_match_audit import require

KEYBOARD = """import evdev,time,sys,subprocess,os
from evdev import ecodes as e
allowed=[getattr(e,"KEY_"+k) for k in "ESC W A S D F Q E T Z C".split()]
with evdev.UInput({e.EV_KEY:allowed},name="SF6 Coach QA Keyboard") as keyboard:
 time.sleep(.8)
 for k in sys.argv[1:]:
  title=subprocess.check_output(['xdotool','getactivewindow','getwindowname'],env=dict(os.environ,DISPLAY=':1'),timeout=1)
  if title.rstrip(b'\\n')!=b'Street Fighter 6': raise RuntimeError('game lost focus')
  code=getattr(e,"KEY_"+k)
  keyboard.write(e.EV_KEY,code,1);keyboard.syn();time.sleep(.10)
  keyboard.write(e.EV_KEY,code,0);keyboard.syn();time.sleep(.28)
"""
FOCUS = 'test "$(DISPLAY=:1 xdotool getactivewindow getwindowname)" = "Street Fighter 6"'
ROOT = Path(__file__).resolve().parents[1]


class Deck:
    def __init__(self, config):
        self.host = config['host']
        require(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.@-]*',self.host), 'invalid SSH alias')
        self.game = PurePosixPath(config['game'])
        require(self.game.is_absolute() and '..' not in self.game.parts, 'expected absolute game path')
        self.remote_dir = str(self.game/'reframework/data/FootworkCoach/native_moves')
        self.ssh = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=6',self.host]

    def run(self, command, data=None):
        return subprocess.check_output([*self.ssh,command],input=data,timeout=25)

    def build(self):
        manifest = str(self.game.parent.parent/'appmanifest_1364780.acf')
        raw = self.run('cat '+shlex.quote(manifest))
        values = re.findall(rb'"buildid"\s+"(\d+)"',raw)
        require(len(values)==1,'Steam build unknown')
        return 'steam-build:'+values[0].decode()

    def key(self,*buttons):
        require(self.session.poll() is None, 'Deck lock lost')
        require(0<len(buttons)<=24 and set(buttons)<=set('ESC W A S D F Q E T Z C'.split()),'unexpected key')
        self.run(FOCUS+' && python3 -c '+shlex.quote(KEYBOARD)+' '+shlex.join(buttons))

    def shot(self,name):
        from PIL import Image
        remote = '/tmp/sf6-training-'+uuid.uuid4().hex+'.png'
        raw = self.run(FOCUS+' && (trap "rm -f '+remote+'" EXIT; '
                       'GAMESCOPE_WAYLAND_DISPLAY=gamescope-0 gamescopectl screenshot '+remote+
                       ' 1 >/dev/null && sleep 1.4 && cat '+remote+')')
        require(raw.startswith(b'\x89PNG') and re.fullmatch('[a-zA-Z0-9_-]+',name),'invalid screenshot')
        save(self.shots/(str(time.time_ns())+'-'+name+'.png'),raw)
        return Image.open(io.BytesIO(raw)).convert('RGB').resize((850,478))

    def __enter__(self):
        # Keep the inhibitor tied to the SSH stream, even if the client exits unexpectedly.
        command = ('flock -n "$HOME/.sf6-training.lock" systemd-run --user --pipe --wait --quiet systemd-inhibit --what=idle:sleep '
                   '--why="SF6 training capture" --mode=block sh -c \'echo ready; cat >/dev/null\'')
        self.session = subprocess.Popen([*self.ssh,command],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        if self.session.stdout.readline()!=b'ready\n':
            self.__exit__()
            raise RuntimeError('Deck lock or sleep inhibitor unavailable')
        return self

    def __exit__(self,*args):
        self.session.stdin.close()
        self.session.stdout.close()
        try:
            self.session.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self.session.kill()
            self.session.wait()

    def check(self):
        require(self.session.poll() is None, 'Deck lock lost')
        self.run(FOCUS)

    def setup(self,remove=False):
        """Install before launching the game. Never replace a different script."""
        paths = [(ROOT/'tools/qa/AAATrainingCapture.lua','AAATrainingCapture.lua'),
                 (ROOT/'tools/qa/qa_native_frames.lua','FootworkCoach/qa_native_frames.lua')]
        payload = {name:p.read_text() for p,name in paths}
        program = r"""import json,sys,os,re,tempfile,shutil
from pathlib import Path
root=Path(sys.argv[1])
files=json.load(sys.stdin)
remove=sys.argv[2]=='remove'
for p in Path('/proc').glob('[0-9]*/comm'):
 try: task=p.read_text(errors='ignore').lower()
 except (FileNotFoundError,ProcessLookupError): continue
 if task.startswith('streetfighter6'): raise ValueError('Close SF6 before preparing/removing the capture scripts')
if not (root/'FootworkCoach.lua').is_file(): raise ValueError('Coach not installed')
if not remove and any((root/name).exists() for name in ('AAAMeasure.lua','AAAMatchCapture.lua')):
 raise ValueError('Other capture script installed')
for name,source in files.items():
 p=root/name
 if p.is_symlink() or p.parent.is_symlink() or (p.exists() and p.read_bytes()!=source.encode()):
  raise ValueError('Existing script differs: '+name)
if not remove:
 manifest=root.parents[3]/'appmanifest_1364780.acf'
 ids=re.findall(r'"buildid"\s+"([0-9]{1,32})"',manifest.read_text())
 if len(ids)!=1: raise ValueError('Steam build unknown')
 env=root.parent/'data/FootworkCoach/install_environment.json'
 if env.is_symlink(): raise ValueError('Unexpected metadata link')
 cfg=json.loads(env.read_bytes()) if env.exists() else dict(schema='footwork-coach.install-environment.v1')
 if cfg.get('schema')!='footwork-coach.install-environment.v1': raise ValueError('Unknown environment format')
 if cfg.get('steam_build_id')!=ids[0]:
  if env.exists():
   backup=Path.home()/'.local/state/sf6-training-coach/backups'
   backup.mkdir(parents=True,exist_ok=True)
   shutil.copy2(env,Path(tempfile.mkdtemp(dir=backup,prefix='capture-'))/env.name)
  cfg['steam_build_id']=ids[0]
  with tempfile.NamedTemporaryFile(dir=env.parent,delete=False) as f:
   f.write(json.dumps(cfg).encode())
  os.replace(f.name,env)
for name in (files if remove else reversed(files)):
 p=root/name
 if remove: p.unlink(missing_ok=True)
 elif not p.exists():
  with p.open('xb') as out: out.write(files[name].encode())
if not remove: (root.parent/'data/FootworkCoach/native_moves').mkdir(parents=True,exist_ok=True)
"""
        self.run(shlex.join(['python3','-c',program,str(self.game/'reframework/autorun'),
                             'remove' if remove else 'install']),json.dumps(payload).encode())
