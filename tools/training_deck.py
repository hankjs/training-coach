"""Deck transport for a dedicated, offline Training Mode sampling session."""
import io
import json
import re
import select
import shlex
import subprocess
import time
import tempfile
import uuid
from pathlib import Path, PurePosixPath

from .archive_io import save
from .cpu_match_audit import require

KEYBOARD = """import evdev,time,sys,subprocess,os
from evdev import ecodes as e
allowed={k:getattr(e,"KEY_"+k) for k in "ESC W A S D F Q E T Z C".split()}
def send(keyboard,keys):
 if not 0<len(keys)<=24 or not set(keys)<=allowed.keys(): raise ValueError("unexpected key")
 for k in keys:
  title=subprocess.check_output(['xdotool','getactivewindow','getwindowname'],env=dict(os.environ,DISPLAY=':1'),timeout=1)
  if title.rstrip(b'\\n')!=b'Street Fighter 6': raise RuntimeError('game lost focus')
  try:
   keyboard.write(e.EV_KEY,allowed[k],1);keyboard.syn();time.sleep(.12)
  finally:
   keyboard.write(e.EV_KEY,allowed[k],0);keyboard.syn()
  time.sleep(.28)
def serve():
 keyboard=None
 try:
  print('ready',flush=True)
  for line in sys.stdin:
   if keyboard is None:
    keyboard=evdev.UInput({e.EV_KEY:list(allowed.values())},name="SF6 Coach QA Keyboard")
    time.sleep(.8)
   send(keyboard,line.split())
   print('released',flush=True)
 finally:
  if keyboard is not None: keyboard.close()
serve()
"""
SCREENSHOT = """import os,sys,time,subprocess,pathlib
p=pathlib.Path(sys.argv[1])
try:
 subprocess.run(['gamescopectl','screenshot',str(p),'1'],env=dict(os.environ,GAMESCOPE_WAYLAND_DISPLAY='gamescope-0'),
                check=True,stdout=subprocess.DEVNULL,timeout=4)
 deadline=time.monotonic()+5
 while time.monotonic()<deadline:
  if p.exists() and p.stat().st_size>20:
   with p.open('rb') as f:
    f.seek(-12,2)
    if f.read()==bytes.fromhex('0000000049454e44ae426082'):
     f.seek(0);sys.stdout.buffer.write(f.read());break
  time.sleep(.03)
 else: raise TimeoutError('incomplete gamescope frame')
finally:
 p.unlink(missing_ok=True)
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
        if hasattr(self,'socket'):
            require(self.session.poll() is None,'Deck lock lost')
            # A vanished master must not silently reconnect outside the lock.
            return subprocess.check_output(['ssh','-o','ProxyCommand=false',*self.ssh[1:],command],input=data,timeout=25)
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
        self.session.stdin.write((shlex.join(buttons)+'\n').encode())
        self.session.stdin.flush()
        require(self.response()==b'released\n','Deck keyboard failed or lost focus')

    def response(self):
        if select.select([self.session.stdout],[],[],20)[0]:
            return self.session.stdout.readline()
        return None

    def shot(self,name):
        from PIL import Image
        remote = '/tmp/sf6-training-'+uuid.uuid4().hex+'.png'
        raw = self.run(FOCUS+' && '+shlex.join(['python3','-c',SCREENSHOT,remote]))
        require(raw.startswith(b'\x89PNG') and re.fullmatch('[a-zA-Z0-9_-]+',name),'invalid screenshot')
        save(self.shots/(str(time.time_ns())+'-'+name+'.png'),raw)
        return Image.open(io.BytesIO(raw)).convert('RGB').resize((850,478))

    def __enter__(self):
        # Keep the inhibitor tied to the SSH stream, even if the client exits unexpectedly.
        command = ('flock -n "$HOME/.sf6-training.lock" systemd-run --user --pipe --wait --quiet systemd-inhibit '
                   '--what=idle:sleep --why="SF6 training capture" --mode=block python3 -u -c '+shlex.quote(KEYBOARD))
        # Reuse one private SSH connection for menus, probes and raw files.
        # The remote lock and idle inhibitor still belong to the keyboard channel.
        self._temp = tempfile.TemporaryDirectory(dir='/tmp',prefix='sf6-')
        self.socket = self._temp.name+'/connection'
        self.ssh[1:1]=['-S',self.socket,'-o','ControlPersist=no']
        try:
            self.session = subprocess.Popen(['ssh','-M',*self.ssh[1:],command],
                                            stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        except BaseException:
            self._cleanup()
            raise
        try:
            if self.response()!=b'ready\n':
                raise RuntimeError('Deck lock or sleep inhibitor unavailable')
        except BaseException:
            self.__exit__()
            raise
        return self

    def _cleanup(self):
        del self.ssh[1:5]
        self._temp.cleanup()
        del self.socket

    def __exit__(self,*args):
        try:
            self.session.stdin.close()
            self.session.stdout.close()
            try:
                self.session.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.session.kill()
                self.session.wait()
        finally:
            self._cleanup()

    def check(self):
        require(self.session.poll() is None, 'Deck lock lost')
        self.run(FOCUS)

    def setup(self,remove=False):
        """Install before launching the game. Never replace a different script."""
        paths = [(ROOT/'tools/qa/AAATrainingCapture.lua','AAATrainingCapture.lua'),
                 (ROOT/'tools/qa/qa_native_frames.lua','FootworkCoach/qa_native_frames.lua')]
        payload = {name:p.read_text() for p,name in paths}
        program = r"""import json,sys,os,re,tempfile,shutil,hashlib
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
# Only remove exact prior normal-only QA revisions. Never replace in place.
previous={'AAATrainingCapture.lua':'4a6032733fcdd38c95d1f05a472f1cccb1f74736222c51bd23806cbbdc3265e5',
          'FootworkCoach/qa_native_frames.lua':'67bed085e1a363707e311a263f8309b25189e9f26e6b3fa77c61024bf2fb4802'}
for name,source in files.items():
 p=root/name
 if p.is_symlink() or p.parent.is_symlink():
  raise ValueError('Existing script differs: '+name)
 if p.exists():
  raw=p.read_bytes()
  if raw!=source.encode() and not (remove and hashlib.sha256(raw).hexdigest()==previous.get(name)):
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
