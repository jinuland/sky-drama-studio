"""Prepare a pinned, isolated FastH3 runtime without touching the serving GPU."""
import concurrent.futures, hashlib, json, os, pathlib, shutil, subprocess, sys, tarfile, urllib.request

ROOT = pathlib.Path('/opt/scene-studio')
(ROOT / 'vendors').mkdir(parents=True, exist_ok=True)
(ROOT / 'data').mkdir(parents=True, exist_ok=True)
data=pathlib.Path(os.environ.get('SCENE_DATA',ROOT/'.runtime/drama-data'))
(data/'fasth3-tested.json').unlink(missing_ok=True)
spec = json.loads(pathlib.Path(__file__).with_name('fasth3.json').read_text())
vendor = ROOT / 'vendors' / ('ComfyUI-' + spec['runtimeRevision'])
if not vendor.is_dir():
    archive = ROOT / 'data' / 'fasth3-runtime.tar.gz'
    urllib.request.urlretrieve('https://codeload.github.com/' + spec['runtimeRepo'] + '/tar.gz/' + spec['runtimeRevision'], archive)
    with tarfile.open(archive) as bundle:
        bundle.extractall(ROOT / 'vendors', filter='data')
    archive.unlink()
env = ROOT / 'fasth3-env'
uv = '/home/ubuntu/.local/bin/uv'
if not (env / 'bin/python').exists():
    subprocess.run([uv, 'venv', '--python', str(ROOT / '.venv/bin/python'), str(env)], check=True)
site = next((env / 'lib').glob('python*/site-packages'))
base_site = next((ROOT / '.venv/lib').glob('python*/site-packages'))
(site / 'scene_cuda.pth').write_text(str(base_site) + '\n')
# Local packages take precedence over the read-only serving environment.
cuda_wheel=os.environ.get('SCENE_FASTH3_CUDA','cu128')
if cuda_wheel not in ('cu128','cu130'):raise ValueError('SCENE_FASTH3_CUDA must be cu128 or cu130')
subprocess.run([uv, 'pip', 'install', '--python', str(env / 'bin/python'),
    '--index', 'https://download.pytorch.org/whl/'+cuda_wheel,
    'torch==2.10.0+'+cuda_wheel, 'torchvision==0.25.0+'+cuda_wheel], check=True)
subprocess.run([uv, 'pip', 'install', '--python', str(env / 'bin/python'), '--no-deps',
    'comfy-kitchen==0.2.39', 'comfy-aimdo==0.5.6', 'torchsde==0.2.6', 'trampoline==0.1.2',
    'spandrel==0.4.2', 'simpleeval==1.0.3', 'blake3==1.0.8', 'av==17.0.0'], check=True)
subprocess.run([uv,'pip','install','--python',str(env/'bin/python'),'soundfile==0.13.1'],check=True)
cache = pathlib.Path('/opt/dlami/nvme/scene-fasth3')
cache.mkdir(parents=True, exist_ok=True)
needed = sum(f['bytes'] for f in spec['files'] if not (cache / f['path']).exists())
if shutil.disk_usage(cache).free < needed + 8 * 1024**3:
    raise RuntimeError('FastH3 cache needs additional disk space; existing models were preserved')
os.environ.setdefault('HF_HUB_DISABLE_XET','1')
from huggingface_hub import hf_hub_download
def download(entry):
    return hf_hub_download(spec['repo'],entry['path'],revision=spec['revision'],local_dir=cache)
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    list(pool.map(download,spec['files']))
verified = []
for entry in spec['files']:
    path = cache / entry['path']
    digest = hashlib.sha256()
    with path.open('rb') as src:
        for block in iter(lambda: src.read(8 * 1024**2), b''): digest.update(block)
    if path.stat().st_size != entry['bytes'] or digest.hexdigest() != entry['sha256']:
        raise RuntimeError('FastH3 artifact verification failed: ' + entry['path'])
    verified.append(entry)
    print('SHA256 verified ' + entry['path'], flush=True)
(cache / 'verified.json').write_text(json.dumps({**spec, 'files': verified}, indent=2))
print('FastH3 preparation complete; no GPU inference performed', flush=True)
